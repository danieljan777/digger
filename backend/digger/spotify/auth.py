"""Logowanie do Spotify: Authorization Code + PKCE, przechowywanie i odświeżanie tokenów."""
from __future__ import annotations

import base64
import hashlib
import secrets
import sqlite3
import threading
import time
from typing import Callable
from urllib.parse import urlencode

import httpx

from digger.config import Settings

AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
SCOPES = (
    "user-top-read user-library-read user-read-recently-played playlist-read-private "
    "playlist-modify-private streaming user-read-email user-read-private "
    "user-read-playback-state user-modify-playback-state"
)
_VERIFIER_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"


class NotConnected(Exception):
    """Brak (ważnego) połączenia ze Spotify — trzeba zalogować się ponownie."""


def make_pkce_pair() -> tuple[str, str]:
    verifier = "".join(secrets.choice(_VERIFIER_ALPHABET) for _ in range(64))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def authorize_url(settings: Settings, state: str, challenge: str) -> str:
    return AUTHORIZE_URL + "?" + urlencode({
        "client_id": settings.spotify_client_id,
        "response_type": "code",
        "redirect_uri": settings.redirect_uri,
        "code_challenge_method": "S256",
        "code_challenge": challenge,
        "state": state,
        "scope": SCOPES,
        "show_dialog": "true",  # po wylogowaniu można wybrać inne konto
    })


class TokenStore:
    def __init__(self, conn: sqlite3.Connection, settings: Settings,
                 transport: httpx.BaseTransport | None = None, now: Callable[[], float] = time.time):
        self.conn = conn
        self.settings = settings
        self.now = now
        self._http = httpx.Client(transport=transport, timeout=20.0)
        self._lock = threading.Lock()

    def save(self, token_json: dict) -> None:
        row = self.conn.execute("select refresh_token from auth where id = 1").fetchone()
        refresh = token_json.get("refresh_token") or (row["refresh_token"] if row else None)
        expires_at = int(self.now()) + int(token_json.get("expires_in", 3600))
        self.conn.execute(
            "insert or replace into auth(id, access_token, refresh_token, expires_at) values (1, ?, ?, ?)",
            (token_json["access_token"], refresh, expires_at),
        )
        self.conn.commit()

    def _clear(self) -> None:
        self.conn.execute("delete from auth")
        self.conn.commit()

    def clear(self) -> None:
        with self._lock:
            self._clear()

    def _post_token(self, data: dict) -> dict:
        resp = self._http.post(TOKEN_URL, data={**data, "client_id": self.settings.spotify_client_id},
                               headers={"Content-Type": "application/x-www-form-urlencoded"})
        if resp.status_code == 400:
            self._clear()
            raise NotConnected("Spotify odrzucił token")
        resp.raise_for_status()
        return resp.json()

    def exchange_code(self, code: str, verifier: str) -> None:
        self.save(self._post_token({
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.settings.redirect_uri,
            "code_verifier": verifier,
        }))

    def is_connected(self) -> bool:
        row = self.conn.execute("select refresh_token from auth where id = 1").fetchone()
        return bool(row and row["refresh_token"])

    def get_access_token(self) -> str:
        with self._lock:
            row = self.conn.execute("select * from auth where id = 1").fetchone()
            if not row or not row["refresh_token"]:
                raise NotConnected("Brak tokenów")
            if row["expires_at"] - self.now() >= 60:
                return row["access_token"]
            self.save(self._post_token({"grant_type": "refresh_token", "refresh_token": row["refresh_token"]}))
            return self.conn.execute("select access_token from auth where id = 1").fetchone()["access_token"]
