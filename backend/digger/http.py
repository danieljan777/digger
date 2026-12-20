"""Klient HTTP: limit tempa, cache w SQLite, ponowienia przy 429/5xx."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Callable

import httpx

BACKOFF = (0.5, 1, 2, 4)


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
    ):
        self.conn = conn
        self.base_url = base_url.rstrip("/")
        self.min_interval_s = min_interval_s
        self.cache_ttl_s = cache_ttl_s
        self.auth = auth
        self.sleep = sleep
        self._last = 0.0
        self._lock = threading.Lock()
        self._http = httpx.Client(transport=transport, timeout=20.0, headers={"User-Agent": user_agent},
                                  follow_redirects=True)

    # --- publiczne -----------------------------------------------------------
    def get_json(self, path: str, params: dict | None = None) -> dict:
        key = None
        if self.cache_ttl_s > 0:
            key = self.base_url + path + "?" + json.dumps(sorted((params or {}).items()), default=str)
            row = self.conn.execute("select body, expires_at from cache_http where key = ?", (key,)).fetchone()
            if row and row["expires_at"] > time.time():
                return json.loads(row["body"])
        resp = self._request("GET", self.base_url + path, params=params)
        data = resp.json() if resp.content else {}
        if key is not None:
            self.conn.execute(
                "insert or replace into cache_http(key, body, expires_at) values (?, ?, ?)",
                (key, json.dumps(data), int(time.time()) + self.cache_ttl_s),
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
        with self._lock:
            if self.min_interval_s > 0:
                wait = self.min_interval_s - (time.monotonic() - self._last)
                if wait > 0:
                    self.sleep(wait)
            self._last = time.monotonic()

    def _request(self, method: str, url: str, **kw) -> httpx.Response:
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
                self.sleep(int(resp.headers.get("Retry-After") or 1))
                continue
            if resp.status_code >= 500:
                if not backoff:
                    raise ApiError(resp.status_code, url, resp.text[:500])
                self.sleep(backoff.pop(0))
                continue
            if resp.status_code >= 400:
                raise ApiError(resp.status_code, url, resp.text[:500])
            return resp
