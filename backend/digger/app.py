"""Aplikacja FastAPI: trasy API i (w trybie produkcyjnym) serwowanie frontendu."""
from __future__ import annotations

import secrets
import sqlite3
import threading
from typing import Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from digger.config import Settings, load_settings
from digger.db import connect
from digger.spotify.auth import NotConnected, TokenStore, authorize_url, make_pkce_pair


class AppState:
    """Wspólny stan procesu: ustawienia, fabryka połączeń, tokeny."""

    def __init__(self, settings: Settings, conn_factory: Callable[[], sqlite3.Connection]):
        self.settings = settings
        self.conn_factory = conn_factory
        self.conn = conn_factory()
        self.store = TokenStore(self.conn, settings)
        self.pending_states: dict[str, str] = {}
        self.lock = threading.Lock()


def create_app(settings: Settings, conn_factory: Callable[[], sqlite3.Connection]) -> FastAPI:
    app = FastAPI(title="Digger")
    state = AppState(settings, conn_factory)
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

    return app


def main() -> FastAPI:
    settings = load_settings()
    return create_app(settings, lambda: connect(settings.db_path))
