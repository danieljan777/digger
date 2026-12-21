"""Deezer API (publiczne, bez klucza): podobni artyści, wytwórnie, ISRC, próbki."""
from __future__ import annotations

from digger.http import ApiClient
from digger.normalize import fold


DURATION_TOLERANCE_MS = 3000


def pick_search_hit(hits: list[dict], artist: str, duration_ms: int | None) -> dict | None:
    """Wyszukiwarka Deezera bywa luźna: bierzemy trafienie z tym samym artystą i zbliżoną długością."""
    from digger.normalize import fold
    for h in hits:
        if fold((h.get("artist") or {}).get("name", "")) != fold(artist):
            continue
        if duration_ms and h.get("duration") and abs(h["duration"] * 1000 - duration_ms) > DURATION_TOLERANCE_MS:
            continue
        return h
    return None


def deezer_body_error(data: dict) -> str | None:
    """Deezer zgłasza błędy w odpowiedzi 200: 4 = limit zapytań, 700 = serwis zajęty, 800 = brak danych."""
    err = data.get("error")
    if not isinstance(err, dict):
        return None
    code = err.get("code")
    if code in (4, 700):
        return "retry"
    if code == 800:
        return None  # zwykła odpowiedź „nie ma” — można ją zapamiętać
    return "fail"


class DeezerApi:
    def __init__(self, client: ApiClient):
        self.c = client

    def _ok(self, data: dict) -> dict | None:
        return None if not data or "error" in data else data

    def search_artist(self, name: str) -> dict | None:
        target = fold(name)
        for a in self.c.get_json("/search/artist", {"q": name, "limit": 10}).get("data", []):
            if fold(a.get("name", "")) == target:
                return a
        return None

    def related_artists(self, artist_id: int, limit: int = 10) -> list[dict]:
        return self.c.get_json(f"/artist/{artist_id}/related", {"limit": limit}).get("data", [])[:limit]

    def search_track(self, artist: str, title: str) -> list[dict]:
        return self.c.get_json("/search", {"q": f"{artist} {title}", "limit": 10}).get("data", [])

    def track(self, track_id: int) -> dict | None:
        return self._ok(self.c.get_json(f"/track/{track_id}"))

    def track_by_isrc(self, isrc: str) -> dict | None:
        return self._ok(self.c.get_json(f"/track/isrc:{isrc}"))

    def album(self, album_id: int) -> dict | None:
        return self._ok(self.c.get_json(f"/album/{album_id}"))

    def album_tracks(self, album_id: int) -> list[dict]:
        return self.c.get_json(f"/album/{album_id}/tracks", {"limit": 100}).get("data", [])

    def artist_albums(self, artist_id: int) -> list[dict]:
        return self.c.get_json(f"/artist/{artist_id}/albums", {"limit": 50}).get("data", [])
