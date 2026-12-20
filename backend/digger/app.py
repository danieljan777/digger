"""Aplikacja FastAPI: trasy API i (w trybie produkcyjnym) serwowanie frontendu."""
from __future__ import annotations

import secrets
import sqlite3
import threading
from typing import Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel

from digger.clients import make_clients
from digger.config import Settings, load_settings
from digger.db import connect
from digger.profile import import_profile
from digger.spotify.auth import NotConnected, TokenStore, authorize_url, make_pkce_pair
from digger.streams import classify_profile

STREAMS = ("electronic", "polish", "excluded")


class AppState:
    """Wspólny stan procesu: ustawienia, fabryka połączeń, tokeny."""

    def __init__(self, settings: Settings, conn_factory: Callable[[], sqlite3.Connection], clients=None):
        self.settings = settings
        self.conn_factory = conn_factory
        self.conn = conn_factory()
        self.store = TokenStore(self.conn, settings)
        self.pending_states: dict[str, str] = {}
        self.lock = threading.RLock()
        self._clients = clients

    @property
    def clients(self):
        """(SpotifyApi, DeezerApi, MusicBrainzApi) — tworzone przy pierwszym użyciu."""
        if self._clients is None:
            self._clients = make_clients(self.conn, self.settings, self.store)
        return self._clients


class ImportBody(BaseModel):
    seed_playlist_id: str | None = None


class ArtistPatch(BaseModel):
    stream: str | None = None
    rap_unlocked: bool | None = None


_ARTIST_FIELDS = "id, name, stream, is_rap, rap_unlocked, profile_weight"


def create_app(settings: Settings, conn_factory: Callable[[], sqlite3.Connection], clients=None) -> FastAPI:
    app = FastAPI(title="Digger")
    state = AppState(settings, conn_factory, clients)
    app.state.digger = state

    @app.exception_handler(NotConnected)
    async def _not_connected(_: Request, __: NotConnected):
        return JSONResponse(status_code=401, content={"detail": "Połącz ponownie ze Spotify"})

    @app.get("/api/auth/login")
    def login():
        verifier, challenge = make_pkce_pair()
        st = secrets.token_urlsafe(16)
        state.pending_states[st] = verifier
        return RedirectResponse(authorize_url(settings, st, challenge), status_code=302)

    @app.get("/callback")
    def callback(request: Request):
        code = request.query_params.get("code", "")
        verifier = state.pending_states.pop(request.query_params.get("state", ""), None)
        if not code or verifier is None:
            raise HTTPException(status_code=400, detail="Nieprawidłowy parametr state — zaloguj się jeszcze raz.")
        state.store.exchange_code(code, verifier)
        return RedirectResponse(settings.frontend_url, status_code=302)

    @app.get("/api/auth/status")
    def status():
        return {"connected": state.store.is_connected()}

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

    return app


def main() -> FastAPI:
    settings = load_settings()
    return create_app(settings, lambda: connect(settings.db_path))
