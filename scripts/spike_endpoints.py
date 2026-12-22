"""Sprawdza, które endpointy Spotify Web API działają dla tej aplikacji (tier Personal).

Uruchom po zalogowaniu (http://127.0.0.1:8787/api/auth/login):
    .venv/bin/python scripts/spike_endpoints.py > docs/spike-results.md

Nie wypisuje zawartości .env ani tokenów.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from digger.config import load_settings  # noqa: E402
from digger.db import connect  # noqa: E402
from digger.http import ApiClient, ApiError  # noqa: E402
from digger.spotify.auth import TokenStore  # noqa: E402


def main() -> int:
    settings = load_settings()
    if not settings.spotify_client_id:
        print("Brak SPOTIFY_CLIENT_ID w .env", file=sys.stderr)
        return 1
    conn = connect(settings.db_path)
    store = TokenStore(conn, settings)
    if not store.is_connected():
        print("Brak połączenia ze Spotify — zaloguj się przez http://127.0.0.1:8787/api/auth/login", file=sys.stderr)
        return 1
    api = ApiClient(conn, base_url="https://api.spotify.com/v1", auth=store.get_access_token, user_agent="Digger/0.1")
    rows: list[tuple[str, str, str]] = []
    ctx: dict = {}

    def check(name: str, path: str, params: dict | None, note) -> None:
        try:
            data = api.get_json(path, params)
            rows.append((name, "200", note(data) if note else ""))
        except ApiError as exc:
            rows.append((name, str(exc.status), "niedostępny"))

    check("GET /me", "/me", None, lambda d: f"product={d.get('product')}")
    check("GET /me/playlists", "/me/playlists", {"limit": 1}, lambda d: f"total={d.get('total')}")
    check("GET /me/top/artists", "/me/top/artists", {"limit": 1, "time_range": "short_term"},
          lambda d: f"items={len(d.get('items', []))}")

    def search_note(d):
        items = d.get("tracks", {}).get("items", [])
        if not items:
            return "brak wyników"
        t = items[0]
        ctx.update(track=t["id"], album=t["album"]["id"], artist=t["artists"][0]["id"])
        return f"isrc={'tak' if (t.get('external_ids') or {}).get('isrc') else 'NIE'}"
    check("GET /search (track)", "/search", {"q": "Tinlicker Reborn", "type": "track", "limit": 1}, search_note)
    check("GET /search (artist)", "/search", {"q": "Tinlicker", "type": "artist", "limit": 1},
          lambda d: f"items={len(d.get('artists', {}).get('items', []))}")
    if ctx:
        check("GET /artists/{id}", f"/artists/{ctx['artist']}", None,
              lambda d: f"genres={'tak' if d.get('genres') else 'NIE/puste'} {d.get('genres', [])[:3]}")
        check("GET /artists?ids=", "/artists", {"ids": ctx["artist"]}, lambda d: f"n={len(d.get('artists', []))}")
        check("GET /artists/{id}/albums", f"/artists/{ctx['artist']}/albums",
              {"include_groups": "album,single", "limit": 5}, lambda d: f"items={len(d.get('items', []))}")
        check("GET /albums/{id}/tracks", f"/albums/{ctx['album']}/tracks", {"limit": 1},
              lambda d: f"items={len(d.get('items', []))}")
        check("GET /tracks?ids=", "/tracks", {"ids": ctx["track"]}, lambda d: f"n={len(d.get('tracks', []))}")

    print("# Wyniki sprawdzenia endpointów Spotify\n")
    print("| endpoint | status | uwaga |\n|---|---|---|")
    for r in rows:
        print(f"| {r[0]} | {r[1]} | {r[2]} |")
    album_ok = any(r[0] == "GET /albums/{id}/tracks" and r[1] == "200" for r in rows)
    print(f"\nZalecenie: ALBUM_TRACKS_VIA_DEEZER={'false' if album_ok else 'true'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
