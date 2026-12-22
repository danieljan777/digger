"""Import profilu gustu ze Spotify: wagi artystów i utworów, lista znanych utworów."""
from __future__ import annotations

import json
import logging
import sqlite3
from collections import defaultdict

from digger.http import ApiError
from digger.normalize import norm_key

log = logging.getLogger(__name__)
RANGE_WEIGHTS = {"short_term": 4, "medium_term": 3, "long_term": 2}
SEED_WEIGHT = 5
LIBRARY_WEIGHT = 1


def track_row(t: dict) -> tuple:
    album = t.get("album") or {}
    images = album.get("images") or []
    return (
        t["id"], t.get("uri"), (t.get("external_ids") or {}).get("isrc"), t.get("name"),
        json.dumps([{"id": a.get("id"), "name": a.get("name")} for a in t.get("artists", [])], ensure_ascii=False),
        album.get("name"), album.get("release_date"), t.get("duration_ms"), images[0]["url"] if images else None,
    )


def import_profile(conn: sqlite3.Connection, sp, seed_playlist_id: str | None) -> dict:
    artist_w: dict[str, float] = defaultdict(float)
    artist_names: dict[str, str] = {}
    track_w: dict[str, float] = defaultdict(float)
    tracks: dict[str, dict] = {}

    def see(t: dict, weight: float) -> None:
        if not t or not t.get("id"):
            return
        tracks[t["id"]] = t
        track_w[t["id"]] += weight
        for a in t.get("artists", []):
            if a.get("id"):
                artist_names[a["id"]] = a.get("name", "")
                artist_w[a["id"]] += weight

    if seed_playlist_id:
        for t in sp.playlist_tracks(seed_playlist_id):
            see(t, SEED_WEIGHT)
    for rng, w in RANGE_WEIGHTS.items():
        for t in sp.top_tracks(rng):
            see(t, w)
        for a in sp.top_artists(rng):
            artist_names[a["id"]] = a["name"]
            artist_w[a["id"]] += w
    for t in sp.saved_tracks():
        see(t, LIBRARY_WEIGHT)
    for t in sp.recently_played():
        see(t, LIBRARY_WEIGHT)
    for pl in sp.my_playlists():
        if pl.get("id") == seed_playlist_id:
            continue
        try:
            for t in sp.playlist_tracks(pl["id"]):
                see(t, 0)
        except ApiError:
            continue  # cudze playlisty: API nie zwraca ich zawartości

    try:
        genres = {a["id"]: a.get("genres", []) for a in sp.artists(list(artist_names))}
    except ApiError as exc:  # tryb deweloperski Spotify: /artists bywa niedostępne — gatunki uzupełni Deezer
        log.warning("Brak gatunków ze Spotify: %s", exc)
        genres = {}

    conn.execute("update artist set profile_weight = 0")
    conn.execute("update track set profile_weight = 0")
    for aid, name in artist_names.items():
        conn.execute(
            "insert into artist(spotify_id, name, genres, profile_weight) values (?, ?, ?, ?) "
            "on conflict(spotify_id) do update set name = excluded.name, genres = excluded.genres, "
            "profile_weight = excluded.profile_weight",
            (aid, name, json.dumps(genres.get(aid, []), ensure_ascii=False), artist_w[aid]))
    for tid, t in tracks.items():
        conn.execute(
            "insert into track(spotify_id, uri, isrc, title, artists_json, album, release_date, duration_ms, "
            "cover_url, profile_weight) values (?,?,?,?,?,?,?,?,?,?) "
            "on conflict(spotify_id) do update set profile_weight = excluded.profile_weight",
            (*track_row(t), track_w[tid]))
        names = [a.get("name", "") for a in t.get("artists", [])]
        conn.execute("insert or ignore into known_track(norm_key, spotify_id) values (?, ?)",
                     (norm_key(names, t.get("name", "")), tid))
    conn.commit()
    return {"artists": len(artist_names), "known_tracks": len(tracks)}


# kolejność ma znaczenie (klucze obce)
_PROFILE_TABLES = ("decision", "batch_item", "batch", "track", "source", "artist", "known_track", "playlist")


def wipe_profile(conn: sqlite3.Connection) -> None:
    """Wylogowanie: usuwa wszystko, co należy do konta. Zostają Client ID i cache katalogu (publiczne dane)."""
    for table in _PROFILE_TABLES:
        conn.execute(f"delete from {table}")
    conn.execute("delete from settings where key != 'spotify_client_id'")
    conn.commit()
