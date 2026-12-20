"""Klient HTTP: limit tempa, cache w SQLite, ponowienia przy 429/5xx."""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from typing import Callable

import httpx

BACKOFF = (0.5, 1, 2, 4)
MAX_RETRY_AFTER_S = 30  # dłużej nie czekamy w miejscu — zgłaszamy 429, porcja zapisze to w notatkach


class _Limiter:
    """Odstęp między zapytaniami do jednego hosta — wspólny dla wszystkich klientów i wątków."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.last = 0.0


_LIMITERS: dict[str, _Limiter] = {}
_LIMITERS_LOCK = threading.Lock()


# Dzienne limity (np. Spotify w trybie deweloperskim: 429 QUOTA_EXCEEDED, Retry-After ~24 h) — pamiętamy blokadę
# per trasa (id w ścieżce zamienione na *), żeby nie pytać ponownie i od razu przejść na zapasowe źródło.
_BLOCKED: dict[str, float] = {}
_ID_SEGMENT = re.compile(r"/(?:[A-Za-z0-9]{22}|\d+)(?=/|$)")


def _route_key(url: str) -> str:
    return _ID_SEGMENT.sub("/*", url.split("?", 1)[0])


def _limiter_for(base_url: str) -> _Limiter:
    with _LIMITERS_LOCK:
        return _LIMITERS.setdefault(base_url, _Limiter())


class ApiError(Exception):
    def __init__(self, status: int, url: str, body: str = ""):
        super().__init__(f"HTTP {status} dla {url}")
        self.status = status
        self.url = url
        self.body = body


class ApiClient:
    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        base_url: str = "",
        min_interval_s: float = 0.0,
        user_agent: str = "Digger/0.1",
        cache_ttl_s: int = 0,
        auth: Callable[[], str] | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        body_error: Callable[[dict], str | None] | None = None,
    ):
        self.conn = conn
        self.base_url = base_url.rstrip("/")
        self.min_interval_s = min_interval_s
        self.cache_ttl_s = cache_ttl_s
        self.auth = auth
        self.sleep = sleep
        self.body_error = body_error  # "retry" / "fail" dla błędów zgłaszanych w treści odpowiedzi 200
        self._limiter = _limiter_for(self.base_url) if min_interval_s > 0 else _Limiter()
        self._http = httpx.Client(transport=transport, timeout=20.0, headers={"User-Agent": user_agent},
                                  follow_redirects=True)

    # --- publiczne -----------------------------------------------------------
    def get_json(self, path: str, params: dict | None = None, ttl: int | None = None) -> dict:
        """`ttl` nadpisuje domyślny czas cache klienta dla tego zapytania (np. katalog Spotify)."""
        ttl = self.cache_ttl_s if ttl is None else ttl
        key = None
        if ttl > 0:
            key = self.base_url + path + "?" + json.dumps(sorted((params or {}).items()), default=str)
            row = self.conn.execute("select body, expires_at from cache_http where key = ?", (key,)).fetchone()
            if row and row["expires_at"] > time.time():
                return json.loads(row["body"])
        url = self.base_url + path
        backoff = list(BACKOFF)
        while True:
            resp = self._request("GET", url, params=params)
            data = resp.json() if resp.content else {}
            verdict = self.body_error(data) if self.body_error and isinstance(data, dict) else None
            if verdict is None:
                break
            if verdict == "retry" and backoff:
                self.sleep(backoff.pop(0))
                continue
            raise ApiError(503 if verdict == "retry" else 502, url, json.dumps(data)[:500])
        if key is not None:
            self.conn.execute(
                "insert or replace into cache_http(key, body, expires_at) values (?, ?, ?)",
                (key, json.dumps(data), int(time.time()) + ttl),
            )
            self.conn.commit()
        return data

    def send_json(self, method: str, path: str, json: dict | None = None, params: dict | None = None) -> dict | None:
        resp = self._request(method, self.base_url + path, params=params, json=json)
        if resp.status_code == 204 or not resp.content:
            return None
        return resp.json()

    def get_bytes(self, url: str) -> bytes:
        return self._request("GET", url).content

    # --- wewnętrzne ----------------------------------------------------------
    def _throttle(self) -> None:
        lim = self._limiter
        with lim.lock:
            if self.min_interval_s > 0 and lim.last:
                wait = self.min_interval_s - (time.monotonic() - lim.last)
                if wait > 0:
                    self.sleep(wait)
            lim.last = time.monotonic()

    def _request(self, method: str, url: str, **kw) -> httpx.Response:
        route = _route_key(url)
        if _BLOCKED.get(route, 0) > time.time():
            raise ApiError(429, url, "dzienny limit wyczerpany — spróbuj jutro")
        backoff = list(BACKOFF)
        rate_limited = 0
        while True:
            self._throttle()
            headers = {}
            if self.auth is not None:
                headers["Authorization"] = f"Bearer {self.auth()}"
            try:
                resp = self._http.request(method, url, headers=headers, **kw)
            except httpx.TransportError:
                if not backoff:
                    raise
                self.sleep(backoff.pop(0))
                continue
            if resp.status_code == 429:
                rate_limited += 1
                if rate_limited > 5:
                    raise ApiError(429, url, resp.text[:500])
                retry_after = int(resp.headers.get("Retry-After") or 1)
                if retry_after > MAX_RETRY_AFTER_S:
                    _BLOCKED[route] = time.time() + retry_after
                    raise ApiError(429, url, f"Retry-After {retry_after} s")
                self.sleep(retry_after)
                continue
            if resp.status_code >= 500:
                if not backoff:
                    raise ApiError(resp.status_code, url, resp.text[:500])
                self.sleep(backoff.pop(0))
                continue
            if resp.status_code >= 400:
                raise ApiError(resp.status_code, url, resp.text[:500])
            return resp
