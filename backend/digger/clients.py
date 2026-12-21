"""Składanie klientów zewnętrznych API z jednego miejsca."""
from __future__ import annotations

import sqlite3

from digger.config import Settings
from digger.deezer import DeezerApi, deezer_body_error
from digger.http import ApiClient
from digger.musicbrainz import MusicBrainzApi
from digger.spotify.api import SpotifyApi
from digger.spotify.auth import TokenStore

USER_AGENT = "Digger/0.1"


def make_clients(conn: sqlite3.Connection, settings: Settings, store: TokenStore) -> tuple[SpotifyApi, DeezerApi, MusicBrainzApi]:
    sp = SpotifyApi(ApiClient(conn, base_url="https://api.spotify.com/v1", auth=store.get_access_token,
                              user_agent=USER_AGENT))
    dz = DeezerApi(ApiClient(conn, base_url="https://api.deezer.com", min_interval_s=0.1,
                             cache_ttl_s=7 * 86400, user_agent=USER_AGENT, body_error=deezer_body_error))
    mb = MusicBrainzApi(ApiClient(conn, base_url="https://musicbrainz.org/ws/2", min_interval_s=1.1,
                                  cache_ttl_s=86400, user_agent=f"{USER_AGENT} ( {settings.mb_contact} )"))
    return sp, dz, mb


def make_raw_client(conn: sqlite3.Connection) -> ApiClient:
    return ApiClient(conn, user_agent=USER_AGENT)
