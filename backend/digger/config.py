"""Ustawienia aplikacji wczytywane z .env / zmiennych środowiskowych."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from dotenv import dotenv_values


@dataclass(frozen=True)
class Settings:
    spotify_client_id: str
    mb_contact: str
    lastfm_api_key: str | None = None
    db_path: Path = Path("data/digger.db")
    host: str = "127.0.0.1"
    port: int = 8787
    redirect_uri: str = "http://127.0.0.1:8787/callback"
    frontend_url: str = "/"
    album_tracks_via_deezer: bool = False
    frontend_dist: Path = Path("frontend/dist")


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "tak"}


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    if env is None:
        env = {**dotenv_values(".env"), **os.environ}
    client_id = (env.get("SPOTIFY_CLIENT_ID") or "").strip()
    if not client_id:
        raise ValueError("Brak SPOTIFY_CLIENT_ID w .env — wpisz Client ID aplikacji ze Spotify for Developers.")
    return Settings(
        spotify_client_id=client_id,
        mb_contact=(env.get("MB_CONTACT") or "https://github.com/digger").strip(),
        lastfm_api_key=(env.get("LASTFM_API_KEY") or "").strip() or None,
        db_path=Path(env.get("DIGGER_DB") or "data/digger.db"),
        frontend_url=(env.get("FRONTEND_URL") or "/").strip(),
        album_tracks_via_deezer=_truthy(env.get("ALBUM_TRACKS_VIA_DEEZER")),
        frontend_dist=Path(env.get("DIGGER_FRONTEND_DIST") or "frontend/dist"),
    )
