"""Aplikacja FastAPI: trasy API i (w trybie produkcyjnym) serwowanie frontendu."""
from __future__ import annotations

import re
import secrets
import sqlite3
import threading
from dataclasses import replace
from pathlib import Path
from typing import Callable, Literal

import httpx

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field, model_validator

from digger.batches import get_batch, start_batch
from digger.clients import make_clients, make_raw_client
from digger.config import Settings, load_settings
from digger.db import connect
from digger.decisions import AlreadyDecided, batch_summary, record_decision
from digger.http import ApiError
from digger.profile import import_profile, wipe_profile
from digger.spotify.auth import NotConnected, TokenStore, authorize_url, make_pkce_pair
from digger.streams import classify_profile

STREAMS = ("electronic", "polish", "excluded")
_CLIENT_ID = re.compile(r"[0-9a-fA-F]{32}")
NOT_ALLOWED = ("Spotify nie wpuszcza tego konta (403). Właściciel aplikacji Spotify musi dopisać jego adres e-mail "
               "w panelu developer.spotify.com → Twoja aplikacja → User Management.")


class AppState:
    """Wspólny stan procesu: ustawienia, fabryka połączeń, tokeny."""

    def __init__(self, settings: Settings, conn_factory: Callable[[], sqlite3.Connection], clients=None):
        self.conn_factory = conn_factory
        self.conn = conn_factory()
        # Client ID ze środowiska/.env wygrywa; bez niego bierzemy zapisany z ekranu startowego
        self.client_id_locked = bool(settings.spotify_client_id)
        if not self.client_id_locked:
            row = self.conn.execute("select value from settings where key = 'spotify_client_id'").fetchone()
            settings = replace(settings, spotify_client_id=row["value"] if row else "")
        self.settings = settings
        # własne połączenie: zapis tokenu nie może zatwierdzić ani wycofać cudzej transakcji na self.conn
        self.store = TokenStore(conn_factory(), settings)
        self.pending_states: dict[str, str] = {}
        self.lock = threading.RLock()
        self._clients = clients
        self._injected = clients is not None

    def set_client_id(self, client_id: str) -> None:
        if client_id != self.settings.spotify_client_id:
            self.store.clear()  # tokeny są przypisane do aplikacji Spotify
        self.conn.execute("insert or replace into settings(key, value) values ('spotify_client_id', ?)", (client_id,))
        self.conn.commit()
        self.settings = self.store.settings = replace(self.settings, spotify_client_id=client_id)

    @property
    def clients(self):
        """(SpotifyApi, DeezerApi, MusicBrainzApi) — tworzone przy pierwszym użyciu."""
        if self._clients is None:
            self._clients = make_clients(self.conn, self.settings, self.store)
        return self._clients

    def clients_for(self, conn: sqlite3.Connection):
        """Klienci dla wątku w tle: własne połączenie (cache), wspólny TokenStore (jeden refresh naraz)."""
        if self._clients is not None and self._injected:
            sp, dz, mb = self._clients
            return sp, dz, mb, None
        sp, dz, mb = make_clients(conn, self.settings, self.store)
        return sp, dz, mb, make_raw_client(conn)


class ClientIdBody(BaseModel):
    client_id: str


class LogoutBody(BaseModel):
    confirm: Literal[True]  # wymusza JSON — zwykły formularz z obcej strony nie wyloguje


class ImportBody(BaseModel):
    seed_playlist_id: str | None = None


class ArtistPatch(BaseModel):
    stream: str | None = None
    rap_unlocked: bool | None = None


DEFAULT_SETTINGS = {"start_pct": 35, "bpm_min": 122, "bpm_max": 135}


class SettingsBody(BaseModel):
    start_pct: int = Field(ge=0, le=60)
    bpm_min: float = Field(ge=60, le=200)
    bpm_max: float = Field(ge=60, le=200)

    @model_validator(mode="after")
    def _range(self):
        if self.bpm_min >= self.bpm_max:
            raise ValueError("bpm_min musi być mniejsze niż bpm_max")
        return self


class BatchBody(BaseModel):
    stream: str
    bpm_min: float | None = None
    bpm_max: float | None = None


class DecisionBody(BaseModel):
    action: str


class PlayBody(BaseModel):
    device_id: str
    uri: str
    position_ms: int = Field(ge=0)


def read_settings(conn: sqlite3.Connection) -> dict:
    stored = {r["key"]: r["value"] for r in conn.execute("select key, value from settings")}
    out = {}
    for k, default in DEFAULT_SETTINGS.items():
        out[k] = type(default)(float(stored[k])) if k in stored else default
    return out


_ARTIST_FIELDS = "id, name, stream, is_rap, rap_unlocked, profile_weight"


def create_app(settings: Settings, conn_factory: Callable[[], sqlite3.Connection], clients=None) -> FastAPI:
    app = FastAPI(title="Digger")
    # tylko lokalne nazwy hosta — strona z obcej domeny przepięta DNS-em na 127.0.0.1 (DNS rebinding) dostaje 400
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    state = AppState(settings, conn_factory, clients)
    # porcje „w budowie” po restarcie serwera nie mają już wątku — zamykamy je, żeby nie blokowały nowych
    state.conn.execute("update batch set status = 'failed', notes = trim(coalesce(notes, '') || "
                       "' przerwana: serwer został zatrzymany') where status = 'building'")
    state.conn.commit()
    app.state.digger = state

    @app.exception_handler(NotConnected)
    async def _not_connected(_: Request, __: NotConnected):
        return JSONResponse(status_code=401, content={"detail": "Połącz ponownie ze Spotify"})

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        if exc.status == 403 and "spotify" in exc.url:
            return JSONResponse(status_code=403, content={"detail": NOT_ALLOWED})
        return JSONResponse(status_code=502, content={"detail": f"Zewnętrzne API odpowiedziało błędem {exc.status}"})

    def back_to_page(login: str | None = None) -> RedirectResponse:
        # okno aplikacji nie ma paska adresu — po logowaniu zawsze wracamy na stronę Diggera
        query = f"?login={login}" if login else ""
        return RedirectResponse(state.settings.frontend_url + query, status_code=302)

    @app.get("/api/auth/login")
    def login():
        if not state.settings.spotify_client_id:
            return back_to_page("setup")
        verifier, challenge = make_pkce_pair()
        st = secrets.token_urlsafe(16)
        state.pending_states[st] = verifier
        return RedirectResponse(authorize_url(state.settings, st, challenge), status_code=302)

    @app.get("/callback")
    def callback(request: Request):
        if request.query_params.get("error"):
            return back_to_page("denied")
        code = request.query_params.get("code", "")
        verifier = state.pending_states.pop(request.query_params.get("state", ""), None)
        if not code or verifier is None:
            return back_to_page("failed")
        try:
            state.store.exchange_code(code, verifier)
        except (NotConnected, httpx.HTTPError):
            return back_to_page("failed")
        return back_to_page()

    @app.get("/api/ping")
    def ping():  # po tym program na Windows poznaje działającego Diggera i że okno jest wciąż otwarte
        return {"app": "digger"}

    @app.get("/api/auth/status")
    def status():
        return {"connected": state.store.is_connected(), "configured": bool(state.settings.spotify_client_id),
                "client_id_locked": state.client_id_locked, "redirect_uri": state.settings.redirect_uri}

    @app.put("/api/auth/client-id", status_code=204)
    def put_client_id(body: ClientIdBody):
        if state.client_id_locked:
            raise HTTPException(status_code=409, detail="Client ID jest ustawiony w pliku .env — zmień go tam")
        client_id = body.client_id.strip()
        if not _CLIENT_ID.fullmatch(client_id):
            raise HTTPException(status_code=422, detail="Client ID to 32 znaki (cyfry i litery a–f). Skopiuj go "
                                                        "z panelu aplikacji Spotify (Settings → Client ID).")
        with state.lock:
            state.set_client_id(client_id)
        return Response(status_code=204)

    @app.post("/api/auth/logout", status_code=204)
    def logout(body: LogoutBody):
        with state.lock:
            if state.conn.execute("select 1 from batch where status = 'building'").fetchone():
                raise HTTPException(status_code=409, detail="Porcja jeszcze się buduje — wyloguj za chwilę")
            wipe_profile(state.conn)
            state.store.clear()
        return Response(status_code=204)

    @app.get("/api/auth/token")
    def token():
        return {"access_token": state.store.get_access_token()}

    # --- profil i nurty -----------------------------------------------------
    @app.get("/api/playlists")
    def playlists():
        sp = state.clients[0]
        return [{"id": p["id"], "name": p["name"], "tracks": (p.get("tracks") or {}).get("total", 0)}
                for p in sp.my_playlists()]

    @app.post("/api/profile/import")
    def profile_import(body: ImportBody):
        sp, dz, _ = state.clients
        with state.lock:
            result = import_profile(state.conn, sp, body.seed_playlist_id)
            classify_profile(state.conn, dz)
        return result

    @app.get("/api/artists")
    def artists(stream: str = "electronic"):
        if stream == "unassigned":
            where, args = "stream is null", ()
        elif stream in STREAMS:
            where, args = "stream = ?", (stream,)
        else:
            raise HTTPException(status_code=422, detail="Nieznany nurt")
        rows = state.conn.execute(
            f"select {_ARTIST_FIELDS} from artist where {where} order by profile_weight desc, name", args)
        return [dict(r) for r in rows]

    @app.patch("/api/artists/{artist_id}")
    def patch_artist(artist_id: int, body: ArtistPatch):
        if body.stream is not None and body.stream not in STREAMS:
            raise HTTPException(status_code=422, detail="Nieznany nurt")
        with state.lock:
            if not state.conn.execute("select 1 from artist where id = ?", (artist_id,)).fetchone():
                raise HTTPException(status_code=404, detail="Nie ma takiego artysty")
            if body.stream is not None:
                state.conn.execute("update artist set stream = ?, stream_locked = 1 where id = ?",
                                   (body.stream, artist_id))
            if body.rap_unlocked is not None:
                state.conn.execute("update artist set rap_unlocked = ? where id = ?",
                                   (int(body.rap_unlocked), artist_id))
            state.conn.commit()
            row = state.conn.execute(f"select {_ARTIST_FIELDS} from artist where id = ?", (artist_id,)).fetchone()
        return dict(row)

    # --- ustawienia i porcje ------------------------------------------------------
    @app.get("/api/settings")
    def get_settings():
        return read_settings(state.conn)

    @app.put("/api/settings")
    def put_settings(body: SettingsBody):
        with state.lock:
            for k, v in body.model_dump().items():
                state.conn.execute("insert or replace into settings(key, value) values (?, ?)", (k, str(v)))
            state.conn.commit()
        return read_settings(state.conn)

    @app.post("/api/batches")
    def create_batch(body: BatchBody):
        if body.stream not in ("electronic", "polish"):
            raise HTTPException(status_code=422, detail="Porcja może być tylko z nurtu electronic albo polish")
        cfg = read_settings(state.conn)
        lo = body.bpm_min if body.bpm_min is not None else cfg["bpm_min"]
        hi = body.bpm_max if body.bpm_max is not None else cfg["bpm_max"]
        if lo >= hi:
            raise HTTPException(status_code=422, detail="bpm_min musi być mniejsze niż bpm_max")
        with state.lock:
            if state.conn.execute("select 1 from batch where status = 'building'").fetchone():
                raise HTTPException(status_code=409, detail="Poprzednia porcja jeszcze się buduje — poczekaj chwilę")
            return {"id": start_batch(state, body.stream, lo, hi)}

    @app.get("/api/batches/{batch_id}")
    def read_batch(batch_id: int):
        b = get_batch(state.conn, batch_id)
        if b is None:
            raise HTTPException(status_code=404, detail="Nie ma takiej porcji")
        return b

    @app.post("/api/batches/{batch_id}/items/{position}/decision", status_code=204)
    def decide(batch_id: int, position: int, body: DecisionBody):
        sp = state.clients[0]
        try:
            with state.lock:
                record_decision(state.conn, sp, batch_id, position, body.action)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except AlreadyDecided:
            raise HTTPException(status_code=409, detail="Ta pozycja ma już decyzję")
        except ApiError as exc:
            raise HTTPException(status_code=502, detail=f"Spotify nie przyjął zmiany (HTTP {exc.status}) — spróbuj jeszcze raz")
        return Response(status_code=204)

    @app.get("/api/batches/{batch_id}/summary")
    def summary(batch_id: int):
        return batch_summary(state.conn, batch_id)

    # --- odtwarzanie ----------------------------------------------------------------
    @app.post("/api/player/play", status_code=204)
    def play(body: PlayBody):
        try:
            state.clients[0].play(body.device_id, body.uri, body.position_ms)
        except ApiError as exc:
            raise HTTPException(status_code=502, detail=f"Spotify nie uruchomił odtwarzania (HTTP {exc.status})")
        return Response(status_code=204)

    @app.get("/api/player/devices")
    def devices():
        return [{"id": d["id"], "name": d["name"], "is_active": d.get("is_active", False)}
                for d in state.clients[0].devices() if d.get("id")]

    mount_frontend(app, settings.frontend_dist)
    return app


def mount_frontend(app: FastAPI, dist: Path) -> None:
    """Zbudowany frontend pod / z fallbackiem SPA. Rejestrowane na końcu, więc /api/* i /callback mają pierwszeństwo."""
    root = dist.resolve()
    index = root / "index.html"
    if not index.is_file():
        return

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Nie ma takiego adresu API")
        candidate = (root / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)
        return FileResponse(index)


def main() -> FastAPI:
    settings = load_settings()
    return create_app(settings, lambda: connect(settings.db_path))
