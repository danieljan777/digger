"""Podział artystów na nurty (Elektronika / Polskie) i wykluczenie rapu."""
from __future__ import annotations

import json
import re
import sqlite3

from digger.http import ApiError

RAP_WORDS = ("rap", "hip hop", "hip-hop", "trap", "drill")
ELECTRONIC_WORDS = ("house", "techno", "trance", "progressive", "edm", "electronic", "electronica", "electro",
                    "dance", "downtempo", "melodic", "deep", "organic", "big room")
POLISH_LETTERS = set("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ")

_RAP_RE = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in RAP_WORDS) + r")\b")


def classify_artist(spotify_genres: list[str], deezer_genres: list[str], name: str,
                    titles: list[str]) -> tuple[str | None, bool]:
    sp = [g.lower() for g in spotify_genres]
    dz = [g.lower() for g in deezer_genres]
    is_rap = any(_RAP_RE.search(g) for g in sp) or "rap/hip hop" in dz
    if any(w in g for g in sp + dz for w in ELECTRONIC_WORDS):
        return "electronic", is_rap
    text = name + "".join(titles)
    if any("polish" in g for g in sp) or any(ch in POLISH_LETTERS for ch in text):
        return "polish", is_rap
    return None, is_rap


def _deezer_genres(dz, deezer_id: int) -> list[str]:
    genres: list[str] = []
    for alb in dz.artist_albums(deezer_id)[:2]:
        data = dz.album(alb["id"]) or {}
        genres += [g["name"] for g in (data.get("genres") or {}).get("data", [])]
    return genres


def classify_profile(conn: sqlite3.Connection, dz) -> None:
    rows = conn.execute("select * from artist where stream_locked = 0").fetchall()
    for a in rows:
        deezer_id = a["deezer_id"]
        dz_genres: list[str] = []
        try:
            if deezer_id is None:
                hit = dz.search_artist(a["name"])
                deezer_id = hit["id"] if hit else None
            if deezer_id is not None:
                dz_genres = _deezer_genres(dz, deezer_id)
        except ApiError:
            pass
        titles = [r["title"] for r in conn.execute(
            "select title from track where json_extract(artists_json, '$[0].id') = ?", (a["spotify_id"],))]
        stream, is_rap = classify_artist(json.loads(a["genres"] or "[]"), dz_genres, a["name"], titles)
        conn.execute("update artist set stream = ?, is_rap = ?, deezer_id = ? where id = ?",
                     (stream, int(is_rap), deezer_id, a["id"]))
    conn.commit()


_NOT_EXCLUDED_RAP = "(a.is_rap = 0 or a.rap_unlocked = 1)"


def seed_artists(conn: sqlite3.Connection, stream: str, limit: int = 15) -> list[sqlite3.Row]:
    return conn.execute(
        f"select a.* from artist a where a.stream = ? and a.profile_weight > 0 and {_NOT_EXCLUDED_RAP} "
        "order by a.profile_weight desc, a.id limit ?", (stream, limit)).fetchall()


def seed_tracks(conn: sqlite3.Connection, stream: str, limit: int = 15) -> list[sqlite3.Row]:
    return conn.execute(
        "select t.* from track t join artist a on a.spotify_id = json_extract(t.artists_json, '$[0].id') "
        f"where a.stream = ? and t.profile_weight > 0 and {_NOT_EXCLUDED_RAP} "
        "order by t.profile_weight desc, t.id limit ?", (stream, limit)).fetchall()
