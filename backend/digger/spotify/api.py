"""Cienka warstwa nad Spotify Web API (tier Personal)."""
from __future__ import annotations

from datetime import date
from typing import Iterator

from digger.http import ApiClient
from digger.normalize import fold


def pad_date(d: str) -> str:
    """'2025' -> '2025-01-01', '2025-06' -> '2025-06-01'."""
    parts = (d or "0000").split("-")
    while len(parts) < 3:
        parts.append("01")
    return "-".join(parts[:3])


CATALOG_PAGE = 10  # maks. limit stron katalogu w trybie deweloperskim Spotify (50 → 400 „Invalid limit”)
CATALOG_TTL_S = 86400  # katalog (wyszukiwanie, albumy) zmienia się wolno, a limity trybu deweloperskiego są małe


class SpotifyApi:
    def __init__(self, client: ApiClient):
        self.c = client

    def _pages(self, path: str, params: dict, key: str | None = None, ttl: int | None = None) -> Iterator[dict]:
        params = dict(params)
        offset = 0
        while True:
            data = self.c.get_json(path, {**params, "offset": offset}, ttl=ttl)
            page = data[key] if key else data
            items = page.get("items", [])
            yield from items
            if not page.get("next") or not items:
                return
            offset += len(items)

    # --- profil użytkownika -------------------------------------------------
    def top_artists(self, time_range: str) -> list[dict]:
        return self.c.get_json("/me/top/artists", {"time_range": time_range, "limit": 50}).get("items", [])

    def top_tracks(self, time_range: str) -> list[dict]:
        return self.c.get_json("/me/top/tracks", {"time_range": time_range, "limit": 50}).get("items", [])

    def saved_tracks(self) -> Iterator[dict]:
        for item in self._pages("/me/tracks", {"limit": 50}):
            if item.get("track"):
                yield item["track"]

    def recently_played(self) -> list[dict]:
        data = self.c.get_json("/me/player/recently-played", {"limit": 50})
        return [i["track"] for i in data.get("items", []) if i.get("track")]

    def my_playlists(self) -> list[dict]:
        return list(self._pages("/me/playlists", {"limit": 50}))

    def playlist_tracks(self, playlist_id: str) -> Iterator[dict]:
        for item in self._pages(f"/playlists/{playlist_id}/items", {"limit": 50}):
            track = item.get("item") or item.get("track")
            if track and track.get("type", "track") == "track" and track.get("id"):
                yield track

    # --- katalog ---------------------------------------------------------------
    def artists(self, ids: list[str]) -> list[dict]:
        out: list[dict] = []
        for i in range(0, len(ids), 50):
            out += self.c.get_json("/artists", {"ids": ",".join(ids[i:i + 50])}, ttl=CATALOG_TTL_S).get("artists", [])
        return [a for a in out if a]

    def tracks(self, ids: list[str]) -> list[dict]:
        out: list[dict] = []
        for i in range(0, len(ids), 50):
            out += self.c.get_json("/tracks", {"ids": ",".join(ids[i:i + 50])}, ttl=CATALOG_TTL_S).get("tracks", [])
        return [t for t in out if t]

    def artist_albums(self, artist_id: str, since: date) -> list[dict]:
        since_s = since.isoformat()
        albums = []
        # tryb deweloperski Spotify: limit stron max 10; lista idzie od najnowszych, więc kończymy na pierwszym starym
        for a in self._pages(f"/artists/{artist_id}/albums", {"include_groups": "album,single", "limit": CATALOG_PAGE},
                            ttl=CATALOG_TTL_S):
            if pad_date(a.get("release_date", "")) < since_s:
                break
            albums.append(a)
        return albums

    def album_tracks(self, album_id: str) -> list[dict]:
        return list(self._pages(f"/albums/{album_id}/tracks", {"limit": CATALOG_PAGE}, ttl=CATALOG_TTL_S))

    def search_artist(self, name: str) -> dict | None:
        target = fold(name)
        items = self.c.get_json("/search", {"q": name, "type": "artist", "limit": 10},
                                 ttl=CATALOG_TTL_S).get("artists", {}).get("items", [])
        return next((a for a in items if fold(a.get("name", "")) == target), None)

    def search_tracks(self, q: str) -> list[dict]:
        return self.c.get_json("/search", {"q": q, "type": "track", "limit": 10}, ttl=CATALOG_TTL_S).get("tracks", {}).get("items", [])

    # --- zapis i odtwarzanie ---------------------------------------------------
    def create_playlist(self, name: str, description: str) -> str:
        data = self.c.send_json("POST", "/me/playlists", json={"name": name, "description": description, "public": False})
        return data["id"]

    def add_to_playlist(self, playlist_id: str, uris: list[str]) -> None:
        self.c.send_json("POST", f"/playlists/{playlist_id}/items", json={"uris": uris})

    def play(self, device_id: str, uri: str, position_ms: int) -> None:
        self.c.send_json("PUT", "/me/player/play", params={"device_id": device_id},
                         json={"uris": [uri], "position_ms": int(position_ms)})

    def devices(self) -> list[dict]:
        return self.c.get_json("/me/player/devices").get("devices", [])
