"""Źródła kandydatów: podobni artyści, wytwórnie, remixerzy/współpracownicy, dwa kroki, nowe od ulubionych.

Każdy generator zwraca `Candidate` z pełnym obiektem utworu Spotify (z polem `album`).
Błąd pojedynczego nasiona (ApiError / httpx) jest pomijany; błąd globalny (np. MusicBrainz
nie odpowiada) idzie do wywołującego, który zapisuje go w notatkach porcji.
"""
from __future__ import annotations

import calendar
import json
import logging
import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Any, Iterator

import httpx

from digger.config import Settings
from digger.http import ApiError
from digger.matching import match_to_spotify
from digger.normalize import fold, norm_key, parse_remixers, version_rank
from digger.spotify.api import pad_date
from digger.streams import deezer_genres, classify_artist

log = logging.getLogger(__name__)
SEED_ERRORS = (ApiError, httpx.HTTPError)
MAX_RELEASES_PER_ARTIST = 3
MAX_LABEL_RELEASES = 15


@dataclass(frozen=True)
class Candidate:
    track: dict
    source_type: str
    source_value: str
    reason: str


@dataclass
class SourceContext:
    conn: sqlite3.Connection
    sp: Any
    dz: Any
    mb: Any
    raw: Any
    settings: Settings
    today: date


def months_ago(d: date, months: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    m += 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _profile_names(ctx: SourceContext) -> set[str]:
    return {fold(r[0]) for r in ctx.conn.execute("select name from artist where profile_weight > 0")}


def _album_info(album: dict) -> dict:
    return {k: album.get(k) for k in ("id", "name", "release_date", "images")}


def _dedupe_versions(tracks: list[dict]) -> list[dict]:
    best: dict[str, dict] = {}
    for t in tracks:
        key = norm_key([a.get("name", "") for a in t.get("artists", [])], t.get("name", ""))
        if key not in best or version_rank(t.get("name", "")) < version_rank(best[key].get("name", "")):
            best[key] = t
    return list(best.values())


def release_tracks(ctx: SourceContext, spotify_album: dict) -> list[dict]:
    album = _album_info(spotify_album)
    tracks = None
    if not ctx.settings.album_tracks_via_deezer:
        try:
            tracks = ctx.sp.album_tracks(spotify_album["id"])
        except ApiError as exc:
            if exc.status != 429:  # dzienny limit Spotify → lista utworów z Deezera
                raise
    if tracks is None:
        tracks = _deezer_album_tracks(ctx, spotify_album)
    return [{**t, "album": album} for t in _dedupe_versions(tracks)]


def _deezer_album_tracks(ctx: SourceContext, spotify_album: dict) -> list[dict]:
    artist = (spotify_album.get("artists") or [{}])[0].get("name", "")
    hits = ctx.dz.search_track(artist, spotify_album.get("name", ""))
    hit = next((h for h in hits if fold((h.get("artist") or {}).get("name", "")) == fold(artist)), None)
    if not hit:
        return []
    tracks = []
    for dt in ctx.dz.album_tracks(hit["album"]["id"]):
        m = match_to_spotify(ctx.sp, artist=(dt.get("artist") or {}).get("name", artist),
                             title=dt.get("title", ""), duration_ms=(dt.get("duration") or 0) * 1000 or None,
                             isrc=dt.get("isrc"))
        if m:
            tracks.append(m)
    return tracks


def _artist_releases(ctx: SourceContext, spotify_artist_id: str, months: int) -> list[dict]:
    albums = ctx.sp.artist_albums(spotify_artist_id, months_ago(ctx.today, months))
    albums = sorted(albums, key=lambda a: pad_date(a.get("release_date", "")), reverse=True)
    out: list[dict] = []
    for alb in albums[:MAX_RELEASES_PER_ARTIST]:
        out += release_tracks(ctx, alb)
    return out


def _is_rap(ctx: SourceContext, deezer_id: int | None, name: str, sp_artist: dict | None) -> bool:
    dz_genres = deezer_genres(ctx.dz, deezer_id) if deezer_id else []
    return classify_artist((sp_artist or {}).get("genres", []), dz_genres, name, [])[1]


def _from_artist(ctx: SourceContext, stream: str, name: str, deezer_id: int | None, months: int,
                 source_type: str, source_value: str, reason: str) -> Iterator[Candidate]:
    sp_artist = ctx.sp.search_artist(name)
    if not sp_artist:
        return
    if stream == "polish" and _is_rap(ctx, deezer_id, name, sp_artist):
        return
    for t in _artist_releases(ctx, sp_artist["id"], months):
        yield Candidate(t, source_type, source_value, reason)


def _deezer_id(ctx: SourceContext, row) -> int | None:
    if row["deezer_id"]:
        return row["deezer_id"]
    hit = ctx.dz.search_artist(row["name"])
    return hit["id"] if hit else None


def from_similar(ctx: SourceContext, stream: str, seeds: list, per_seed: int = 10,
                 months: int = 24) -> Iterator[Candidate]:
    skip = _profile_names(ctx)
    seen: set[str] = set()
    for s in seeds:
        try:
            dz_id = _deezer_id(ctx, s)
            if dz_id is None:
                continue
            for rel in ctx.dz.related_artists(dz_id, limit=per_seed):
                key = fold(rel["name"])
                if key in skip or key in seen:
                    continue
                seen.add(key)
                yield from _from_artist(ctx, stream, rel["name"], rel.get("id"), months, "similar", s["name"],
                                        f"podobny do {s['name']}")
        except SEED_ERRORS as exc:
            log.warning("Źródło similar: pomijam nasiono %s (%s)", s["name"], exc)


def _seed_artists_of(row) -> list[dict]:
    return json.loads(row["artists_json"] or "[]")


def from_labels(ctx: SourceContext, seed_tracks: list, months: int = 12) -> Iterator[Candidate]:
    since = months_ago(ctx.today, months)
    done: set[str] = set()
    for st in seed_tracks:
        artists = _seed_artists_of(st)
        seed_artist = artists[0]["name"] if artists else ""
        try:
            hit = ctx.dz.track_by_isrc(st["isrc"]) if st["isrc"] else None
            if not hit:
                found = ctx.dz.search_track(seed_artist, st["title"])
                hit = found[0] if found else None
            album = ctx.dz.album(hit["album"]["id"]) if hit else None
            label = (album or {}).get("label")
        except SEED_ERRORS as exc:
            log.warning("Źródło label: pomijam %s (%s)", st["title"], exc)
            continue
        if not label or label in done:
            continue
        done.add(label)
        mbid = ctx.mb.find_label(label)  # błąd MusicBrainz jest globalny — idzie wyżej
        if not mbid:
            continue
        for rel in ctx.mb.label_releases(mbid, since)[:MAX_LABEL_RELEASES]:
            try:
                m = match_to_spotify(ctx.sp, artist=rel["artist"], title=rel["title"])
                if not m:
                    continue
                for t in release_tracks(ctx, m["album"]):
                    yield Candidate(t, "label", label, f"wytwórnia {label}, jak {seed_artist}")
            except SEED_ERRORS as exc:
                log.warning("Źródło label: pomijam wydanie %s (%s)", rel["title"], exc)


def from_remixers(ctx: SourceContext, stream: str, seed_tracks: list, months: int = 24) -> Iterator[Candidate]:
    skip = _profile_names(ctx)
    seen: set[str] = set()
    for st in seed_tracks:
        artists = _seed_artists_of(st)
        names = parse_remixers(st["title"]) + [a["name"] for a in artists[1:]]
        for name in names:
            if fold(name) in skip or fold(name) in seen:
                continue
            seen.add(fold(name))
            try:
                hit = ctx.dz.search_artist(name)
                if not hit and " " in name:
                    hit = ctx.dz.search_artist(name.rsplit(" ", 1)[0])
                if not hit:
                    continue
                yield from _from_artist(ctx, stream, hit["name"], hit["id"], months, "remixer", hit["name"],
                                        f"remix/współpraca: {hit['name']} (z „{st['title']}”)")
            except SEED_ERRORS as exc:
                log.warning("Źródło remixer: pomijam %s (%s)", name, exc)


def from_two_hop(ctx: SourceContext, stream: str, good_values: list[str], per_mid: int = 5,
                 months: int = 24) -> Iterator[Candidate]:
    skip = _profile_names(ctx)
    seen: set[str] = set()
    for seed_name in good_values:
        try:
            hit = ctx.dz.search_artist(seed_name)
            if not hit:
                continue
            for mid in ctx.dz.related_artists(hit["id"], limit=per_mid):
                if fold(mid["name"]) in skip:
                    continue
                for far in ctx.dz.related_artists(mid["id"], limit=per_mid):
                    key = fold(far["name"])
                    if key in skip or key in seen or key == fold(seed_name):
                        continue
                    seen.add(key)
                    yield from _from_artist(ctx, stream, far["name"], far.get("id"), months, "two_hop", mid["name"],
                                            f"dwa kroki od {seed_name} (przez {mid['name']})")
        except SEED_ERRORS as exc:
            log.warning("Źródło two_hop: pomijam %s (%s)", seed_name, exc)


def from_favorites_new(ctx: SourceContext, stream: str, seeds: list, months: int = 6) -> Iterator[Candidate]:
    for s in seeds:
        try:
            for t in _artist_releases(ctx, s["spotify_id"], months):
                yield Candidate(t, "fav_new", s["name"], f"nowe od {s['name']}")
        except SEED_ERRORS as exc:
            log.warning("Źródło fav_new: pomijam %s (%s)", s["name"], exc)
