"""Budowanie porcji w tle: faza A (pierwsze 5 szybko), faza B (dopełnienie do 20)."""
from __future__ import annotations

import json
import logging
import os
from itertools import islice
import sqlite3
import threading
from datetime import date, datetime, timezone
from typing import Callable, Iterable
from urllib.parse import urlparse

from digger.http import ApiError
from digger.deezer import pick_search_hit
from digger.normalize import fold, norm_key
from digger.profile import track_row
from digger.ranking import compose_batch, filter_candidates, source_weight
from digger.sources import (Candidate, SourceContext, from_favorites_new, from_labels, from_remixers, from_similar,
                            from_two_hop)
from digger.spotify.auth import NotConnected
from digger.streams import seed_artists, seed_tracks
from digger.tempo import ensure_tempo

log = logging.getLogger(__name__)
BATCH_SIZE = 20
PHASE_A_SIZE = 5
PHASE_A_SEEDS = 5
PHASE_A_FAV_LIMIT, PHASE_A_SIMILAR_LIMIT, PHASE_B_LIMIT = 10, 30, 60  # kandydatów na źródło
TEMPO_A, TEMPO_B = 20, 60
SOURCE_LABELS = {"fav_new": "nowe od ulubionych", "similar": "podobni artyści", "label": "wytwórnie",
                 "remixer": "remixerzy i współpracownicy", "two_hop": "dwa kroki"}
HOSTS = {"musicbrainz.org": "MusicBrainz", "api.deezer.com": "Deezer", "api.spotify.com": "Spotify"}


# --- zapis ----------------------------------------------------------------------

def upsert_track(conn: sqlite3.Connection, track: dict) -> int:
    row = track_row(track)
    conn.execute(
        "insert into track(spotify_id, uri, isrc, title, artists_json, album, release_date, duration_ms, cover_url) "
        "values (?,?,?,?,?,?,?,?,?) on conflict(spotify_id) do update set "
        "uri = excluded.uri, title = excluded.title, artists_json = excluded.artists_json, album = excluded.album, "
        "release_date = excluded.release_date, duration_ms = excluded.duration_ms, "
        "cover_url = coalesce(excluded.cover_url, track.cover_url), isrc = coalesce(excluded.isrc, track.isrc)", row)
    return conn.execute("select id from track where spotify_id = ?", (track["id"],)).fetchone()[0]


def upsert_source(conn: sqlite3.Connection, type_: str, value: str, stream: str) -> int:
    conn.execute("insert or ignore into source(type, value, stream) values (?, ?, ?)", (type_, value, stream))
    return conn.execute("select id from source where type = ? and value = ? and stream = ?",
                        (type_, value, stream)).fetchone()[0]


def new_batch(conn: sqlite3.Connection, stream: str, bpm_min: float, bpm_max: float) -> int:
    cur = conn.execute("insert into batch(stream, status, bpm_min, bpm_max, notes, created_at) "
                       "values (?, 'building', ?, ?, '', ?)",
                       (stream, bpm_min, bpm_max, datetime.now(timezone.utc).isoformat(timespec="seconds")))
    conn.commit()
    return cur.lastrowid


def ensure_label(conn: sqlite3.Connection, dz, track_id: int) -> None:
    """Wytwórnia na kartę utworu: Deezer album.label (po ISRC albo wyszukaniu)."""
    row = conn.execute("select * from track where id = ?", (track_id,)).fetchone()
    if row is None or row["label"] or dz is None:
        return
    try:
        hit = dz.track_by_isrc(row["isrc"]) if row["isrc"] else None
        if not hit:
            artists = json.loads(row["artists_json"] or "[]")
            artist = artists[0]["name"] if artists else ""
            hit = pick_search_hit(dz.search_track(artist, row["title"] or ""), artist, row["duration_ms"])
        album = dz.album(hit["album"]["id"]) if hit else None
    except ApiError:
        return
    if album and album.get("label"):
        conn.execute("update track set label = ? where id = ?", (album["label"], track_id))
        conn.commit()


# --- budowanie ------------------------------------------------------------------

def _describe(exc: Exception) -> str:
    if isinstance(exc, ApiError):
        return f"{HOSTS.get(urlparse(exc.url).hostname or '', urlparse(exc.url).hostname)} {exc.status}"
    return type(exc).__name__


class _Builder:
    def __init__(self, ctx: SourceContext, batch_id: int):
        self.ctx = ctx
        self.conn = ctx.conn
        self.batch_id = batch_id
        b = self.conn.execute("select * from batch where id = ?", (batch_id,)).fetchone()
        self.stream = b["stream"]
        self.bpm_range = (b["bpm_min"], b["bpm_max"]) if self.stream == "electronic" else None
        self.notes: list[str] = []
        self.track_ids: dict[str, int] = {}
        self.known = {r[0] for r in self.conn.execute("select norm_key from known_track")}
        self.judged = {r[0] for r in self.conn.execute(
            "select t.spotify_id from decision d join track t on t.id = d.track_id")}
        self.weights = {(r["type"], r["value"]): source_weight(r["hits"], r["tries"]) for r in self.conn.execute(
            "select type, value, hits, tries from source where stream = ? and tries > 0", (self.stream,))}
        self.saved: list[Candidate] = []
        self.excluded = {fold(r[0]) for r in self.conn.execute("select name from artist where stream = 'excluded'")}

    # źródła
    def collect(self, source_type: str, make: Callable[[], Iterable[Candidate]],
                limit: int | None = None) -> list[Candidate]:
        """Źródła są generatorami — bierzemy tylko `limit` kandydatów, żeby nie przepalać limitów API."""
        try:
            return list(islice(make(), limit))
        except NotConnected:
            raise
        except Exception as exc:  # źródło padło — porcja powstaje bez niego
            log.warning("Źródło %s nie działa: %s", source_type, exc)
            self.notes.append(f"brak źródła: {SOURCE_LABELS[source_type]} ({_describe(exc)})")
            self._save_notes()
            return []

    def _save_notes(self) -> None:
        self.conn.execute("update batch set notes = ? where id = ?", ("; ".join(self.notes), self.batch_id))
        self.conn.commit()

    # tempo
    def bpm_of(self, spotify_id: str) -> float | None:
        tid = self.track_ids.get(spotify_id)
        if tid is None:
            return None
        row = self.conn.execute("select bpm, bpm_status from track where id = ?", (tid,)).fetchone()
        return row["bpm"] if row and row["bpm_status"] == "ok" else None

    def _register(self, cands: list[Candidate]) -> None:
        for c in cands:
            if c.track["id"] not in self.track_ids:
                self.track_ids[c.track["id"]] = upsert_track(self.conn, c.track)
        self.conn.commit()

    def pick(self, cands: list[Candidate], size: int, tempo_budget: int) -> list[Candidate]:
        exclude_ids = self.judged | {c.track["id"] for c in self.saved}
        exclude_keys = self.known | {norm_key([a["name"] for a in c.track["artists"]], c.track["name"])
                                     for c in self.saved}
        cands = [c for c in cands if not any(fold(a["name"]) in self.excluded for a in c.track["artists"])]
        pool = filter_candidates(cands, known_keys=exclude_keys, judged_ids=exclude_ids, stream=self.stream,
                                 bpm_range=None, bpm_of=lambda _: None)
        self._register(pool)
        if self.stream == "electronic":
            # najpierw wstępny wybór bez BPM, tylko dla niego liczymy tempo (to najdroższy krok)
            shortlist = compose_batch(pool, weights=self.weights, size=tempo_budget, stream="polish",
                                      bpm_of=lambda _: None, today=self.ctx.today, already=self.saved)
            for c in shortlist:
                ensure_tempo(self.conn, self.ctx.dz, self.ctx.raw, self.track_ids[c.track["id"]])
            analyzed = {c.track["id"] for c in shortlist}
            pool = [c for c in pool if c.track["id"] in analyzed]
            pool = filter_candidates(pool, known_keys=exclude_keys, judged_ids=exclude_ids, stream=self.stream,
                                     bpm_range=self.bpm_range, bpm_of=self.bpm_of)
        return compose_batch(pool, weights=self.weights, size=size, stream=self.stream, bpm_of=self.bpm_of,
                             today=self.ctx.today, already=self.saved)

    def save(self, chosen: list[Candidate]) -> None:
        for c in chosen:
            tid = self.track_ids[c.track["id"]]
            if c.source_type == "label":
                self.conn.execute("update track set label = coalesce(label, ?) where id = ?", (c.source_value, tid))
            ensure_label(self.conn, self.ctx.dz, tid)
            sid = upsert_source(self.conn, c.source_type, c.source_value, self.stream)
            self.conn.execute("insert into batch_item(batch_id, position, track_id, source_id, reason) "
                              "values (?, ?, ?, ?, ?)", (self.batch_id, len(self.saved), tid, sid, c.reason))
            self.saved.append(c)
        self.conn.commit()

    def run(self) -> None:
        ctx, stream = self.ctx, self.stream
        seeds = seed_artists(self.conn, stream)
        stracks = seed_tracks(self.conn, stream)
        first = seeds[:PHASE_A_SEEDS]
        # Faza A — szybko coś do słuchania
        pool = self.collect("fav_new", lambda: from_favorites_new(ctx, stream, first), PHASE_A_FAV_LIMIT)
        pool += self.collect("similar", lambda: from_similar(ctx, stream, first), PHASE_A_SIMILAR_LIMIT)
        self.save(self.pick(pool, PHASE_A_SIZE, TEMPO_A))
        # Faza B — reszta źródeł
        rest = seeds[PHASE_A_SEEDS:]
        good = [v for (t, v), w in self.weights.items() if t == "similar" and w > 0.5 and self._tries(t, v) >= 3]
        pool += self.collect("fav_new", lambda: from_favorites_new(ctx, stream, rest), PHASE_B_LIMIT)
        pool += self.collect("similar", lambda: from_similar(ctx, stream, rest), PHASE_B_LIMIT)
        if stream == "electronic":
            pool += self.collect("label", lambda: from_labels(ctx, stracks), PHASE_B_LIMIT)
        pool += self.collect("remixer", lambda: from_remixers(ctx, stream, stracks), PHASE_B_LIMIT)
        if good:
            pool += self.collect("two_hop", lambda: from_two_hop(ctx, stream, good), PHASE_B_LIMIT)
        if len(self.saved) < BATCH_SIZE:
            self.save(self.pick(pool, BATCH_SIZE - len(self.saved), TEMPO_B))

    def _tries(self, type_: str, value: str) -> int:
        row = self.conn.execute("select tries from source where type = ? and value = ? and stream = ?",
                                (type_, value, self.stream)).fetchone()
        return row[0] if row else 0


def build_batch(ctx: SourceContext, batch_id: int) -> None:
    builder = _Builder(ctx, batch_id)
    try:
        builder.run()
        status = "ready"
    except NotConnected:
        builder.notes.append("Połącz ponownie ze Spotify")
        status = "failed"
    except Exception as exc:
        log.exception("Budowanie porcji %s nie powiodło się", batch_id)
        builder.notes.append(f"błąd: {type(exc).__name__}: {exc}")
        status = "failed"
    ctx.conn.execute("update batch set status = ?, notes = ? where id = ?",
                     (status, "; ".join(builder.notes), batch_id))
    ctx.conn.commit()


def _lower_priority() -> None:
    """Wątek budujący porcję (pobieranie próbek, librosa) ustępuje innym procesom, np. przeglądarce z dźwiękiem."""
    try:
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)
    except (AttributeError, OSError):  # Windows albo brak uprawnień — trudno, działamy z normalnym priorytetem
        pass


def start_batch(app_state, stream: str, bpm_min: float, bpm_max: float) -> int:
    batch_id = new_batch(app_state.conn, stream, bpm_min, bpm_max)

    def work() -> None:
        _lower_priority()
        conn = app_state.conn_factory()  # własne połączenie SQLite dla wątku
        try:
            sp, dz, mb, raw = app_state.clients_for(conn)
            ctx = SourceContext(conn=conn, sp=sp, dz=dz, mb=mb, raw=raw, settings=app_state.settings,
                                today=date.today())
            build_batch(ctx, batch_id)
        finally:
            conn.close()

    threading.Thread(target=work, name=f"batch-{batch_id}", daemon=True).start()
    return batch_id


# --- odczyt ---------------------------------------------------------------------

def get_batch(conn: sqlite3.Connection, batch_id: int) -> dict | None:
    b = conn.execute("select * from batch where id = ?", (batch_id,)).fetchone()
    if b is None:
        return None
    rows = conn.execute(
        "select bi.position, bi.reason, d.action as decision, t.* from batch_item bi "
        "join track t on t.id = bi.track_id "
        "left join decision d on d.batch_id = bi.batch_id and d.position = bi.position "
        "where bi.batch_id = ? order by bi.position", (batch_id,)).fetchall()
    items = []
    for r in rows:
        items.append({
            "position": r["position"], "reason": r["reason"], "decision": r["decision"],
            "track": {"id": r["id"], "spotify_id": r["spotify_id"], "uri": r["uri"], "title": r["title"],
                      "artists": [a["name"] for a in json.loads(r["artists_json"] or "[]")], "album": r["album"],
                      "label": r["label"], "release_date": r["release_date"], "duration_ms": r["duration_ms"],
                      "cover_url": r["cover_url"], "bpm": r["bpm"], "bpm_status": r["bpm_status"]},
        })
    return {"id": b["id"], "stream": b["stream"], "status": b["status"], "notes": b["notes"] or "",
            "bpm_min": b["bpm_min"], "bpm_max": b["bpm_max"], "items": items}
