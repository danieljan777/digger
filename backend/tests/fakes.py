"""Atrapy klientów API do testów (bez sieci)."""
from __future__ import annotations


def sp_track(tid: str, name: str, artist: str, artist_id: str | None = None, *, duration_ms: int = 300_000,
             isrc: str | None = None, release_date: str = "2026-10-01", album_id: str | None = None,
             extra_artists: list[tuple[str, str]] | None = None) -> dict:
    artists = [{"id": artist_id or f"id_{artist}", "name": artist}]
    artists += [{"id": i, "name": n} for i, n in (extra_artists or [])]
    t = {"id": tid, "uri": f"spotify:track:{tid}", "name": name, "duration_ms": duration_ms,
         "artists": artists,
         "album": {"id": album_id or f"alb_{tid}", "name": name, "release_date": release_date,
                   "images": [{"url": f"https://img/{tid}"}]}}
    if isrc:
        t["external_ids"] = {"isrc": isrc}
    return t


class FakeSpotify:
    def __init__(self):
        self.reborn = sp_track("t_reborn", "Reborn", "Tinlicker", "id_Tinlicker", isrc="GBENL2504614")
        self.szum = sp_track("t_szum", "Szum", "Kaśka Sochacka")
        self.pretoria = sp_track("t_pretoria", "Pretoria", "Nora En Pure")
        self.environ = sp_track("t_environ", "Environ", "Kölsch")
        self.genres = {"id_Tinlicker": ["melodic house"], "id_Kaśka Sochacka": ["polish indie"],
                       "id_Nora En Pure": ["deep house"], "id_Kölsch": ["minimal techno"]}
        self.distinct_track_count = 4
        self.created: list[tuple[str, str]] = []
        self.added: list[tuple[str, list[str]]] = []
        self.played: list[tuple[str, str, int]] = []

    def expected_weight(self, name: str) -> float:
        return {"Tinlicker": 5 + 4 + 4 + 1, "Kaśka Sochacka": 3, "Nora En Pure": 1, "Kölsch": 0}[name]

    def top_tracks(self, time_range):
        return {"short_term": [self.reborn], "medium_term": [self.szum], "long_term": []}[time_range]

    def top_artists(self, time_range):
        a = {"id": "id_Tinlicker", "name": "Tinlicker", "genres": ["melodic house"]}
        return {"short_term": [a], "medium_term": [], "long_term": []}[time_range]

    def saved_tracks(self):
        yield self.pretoria

    def recently_played(self):
        return [self.reborn]

    def my_playlists(self):
        return [{"id": "seed", "name": "Wrapped kopia", "tracks": {"total": 1}},
                {"id": "own2", "name": "Moja", "tracks": {"total": 1}}]

    def playlist_tracks(self, pid):
        yield from {"seed": [self.reborn], "own2": [self.environ]}[pid]

    def artists(self, ids):
        return [{"id": i, "name": i.removeprefix("id_"), "genres": self.genres.get(i, [])} for i in ids]

    # zapis / odtwarzanie
    def create_playlist(self, name, description):
        self.created.append((name, description))
        return "pl-" + ("electronic" if "Elektronika" in name else "polish")

    def add_to_playlist(self, playlist_id, uris):
        self.added.append((playlist_id, list(uris)))

    def play(self, device_id, uri, position_ms):
        self.played.append((device_id, uri, position_ms))

    def devices(self):
        return []


class FakeDeezer:
    """Konfigurowalna atrapa Deezera."""

    def __init__(self, artists: dict[str, dict] | None = None, album_genres: dict[int, list[str]] | None = None):
        # artists: nazwa -> {"id": int, "albums": [album_id], "related": [nazwy]}
        self.artists_by_name = artists or {}
        self.album_genres = album_genres or {}
        self.tracks_by_isrc: dict[str, dict] = {}
        self.search_results: dict[str, list[dict]] = {}
        self.albums: dict[int, dict] = {}

    def search_artist(self, name):
        a = self.artists_by_name.get(name)
        return {"id": a["id"], "name": name} if a else None

    def _by_id(self, artist_id):
        for name, a in self.artists_by_name.items():
            if a["id"] == artist_id:
                return name, a
        return None, None

    def artist_albums(self, artist_id):
        _, a = self._by_id(artist_id)
        return [{"id": x} for x in (a or {}).get("albums", [])]

    def related_artists(self, artist_id, limit=10):
        _, a = self._by_id(artist_id)
        out = []
        for n in (a or {}).get("related", [])[:limit]:
            out.append({"id": self.artists_by_name[n]["id"], "name": n})
        return out

    def album(self, album_id):
        if album_id in self.albums:
            return self.albums[album_id]
        return {"id": album_id, "genres": {"data": [{"name": g} for g in self.album_genres.get(album_id, [])]}}

    def track_by_isrc(self, isrc):
        return self.tracks_by_isrc.get(isrc)

    def search_track(self, artist, title):
        return self.search_results.get(f"{artist}|{title}", [])

    def album_tracks(self, album_id):
        return self.albums.get(album_id, {}).get("tracks", [])


class FakeMb:
    def __init__(self, labels: dict[str, str] | None = None, releases: dict[str, list[dict]] | None = None,
                 fail: Exception | None = None):
        self.labels = labels or {}
        self.releases = releases or {}
        self.fail = fail

    def find_label(self, name):
        if self.fail:
            raise self.fail
        return self.labels.get(name)

    def label_releases(self, mbid, since):
        return [r for r in self.releases.get(mbid, []) if r["date"] >= since.isoformat()]


class CatalogSpotify:
    """Atrapa katalogu Spotify: artyści -> albumy -> utwory."""

    def __init__(self, artists: dict[str, dict]):
        # artists: nazwa -> {"genres": [...], "albums": [(album_id, name, release_date, [tytuły])]}
        self.artists_by_name = artists
        self.since_seen: set = set()
        self.search_results: dict[str, list[dict]] = {}
        self.albums: dict[str, dict] = {}
        self.tracks: dict[str, list[dict]] = {}
        for name, a in artists.items():
            for alb_id, alb_name, rdate, titles in a.get("albums", []):
                self.albums[alb_id] = {"id": alb_id, "name": alb_name, "release_date": rdate,
                                       "images": [{"url": f"https://img/{alb_id}"}],
                                       "artists": [{"id": f"sp_{name}", "name": name}]}
                self.tracks[alb_id] = [{"id": f"{alb_id}_{i}", "uri": f"spotify:track:{alb_id}_{i}", "name": t,
                                        "duration_ms": 300_000, "artists": [{"id": f"sp_{name}", "name": name}]}
                                       for i, t in enumerate(titles)]

    def search_artist(self, name):
        a = self.artists_by_name.get(name)
        return {"id": f"sp_{name}", "name": name, "genres": a.get("genres", [])} if a else None

    def artist_albums(self, artist_id, since):
        from digger.spotify.api import pad_date
        self.since_seen.add(since)
        name = artist_id.removeprefix("sp_")
        return [self.albums[a[0]] for a in self.artists_by_name.get(name, {}).get("albums", [])
                if pad_date(a[2]) >= since.isoformat()]

    def album_tracks(self, album_id):
        return [dict(t) for t in self.tracks.get(album_id, [])]

    def search_tracks(self, q):
        return self.search_results.get(q, [])


def cand(artist: str, title: str, *, id: str | None = None, duration_ms: int = 300_000, source_type: str = "similar",
         source_value: str = "S", release_date: str = "2026-10-01"):
    from digger.sources import Candidate
    tid = id or f"{artist}:{title}"
    track = {"id": tid, "uri": f"spotify:track:{tid}", "name": title, "duration_ms": duration_ms,
             "artists": [{"id": f"id_{artist}", "name": artist}],
             "album": {"name": title, "release_date": release_date, "images": []}}
    return Candidate(track, source_type, source_value, f"powód {source_value}")
