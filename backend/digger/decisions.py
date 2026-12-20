"""Decyzje „bierz / dalej”: zapis, uczenie wag źródeł, dodawanie do playlist nurtów."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

PLAYLIST_NAMES = {"electronic": "Digger · Elektronika", "polish": "Digger · Polskie"}
PLAYLIST_DESCRIPTION = "Wykopaliska z Diggera"
ACTIONS = ("take", "skip")


class AlreadyDecided(Exception):
    """Ta pozycja porcji ma już decyzję (np. podwójne naciśnięcie klawisza)."""


def ensure_stream_playlist(conn: sqlite3.Connection, sp, stream: str) -> str:
    row = conn.execute("select spotify_id from playlist where stream = ?", (stream,)).fetchone()
    if row:
        return row[0]
    pid = sp.create_playlist(PLAYLIST_NAMES[stream], PLAYLIST_DESCRIPTION)
    conn.execute("insert into playlist(stream, spotify_id) values (?, ?)", (stream, pid))
    conn.commit()
    return pid


def record_decision(conn: sqlite3.Connection, sp, batch_id: int, position: int, action: str) -> None:
    if action not in ACTIONS:
        raise ValueError(f"Nieznana decyzja: {action}")
    item = conn.execute(
        "select bi.track_id, bi.source_id, b.stream, t.uri from batch_item bi join batch b on b.id = bi.batch_id "
        "join track t on t.id = bi.track_id where bi.batch_id = ? and bi.position = ?", (batch_id, position)).fetchone()
    if item is None:
        raise LookupError("Nie ma takiej pozycji w porcji")
    if conn.execute("select 1 from decision where batch_id = ? and position = ?", (batch_id, position)).fetchone():
        raise AlreadyDecided()
    playlist_id = ensure_stream_playlist(conn, sp, item["stream"]) if action == "take" else None
    try:
        try:
            conn.execute("insert into decision(batch_id, position, track_id, action, created_at) values (?,?,?,?,?)",
                         (batch_id, position, item["track_id"], action,
                          datetime.now(timezone.utc).isoformat(timespec="seconds")))
        except sqlite3.IntegrityError as exc:
            raise AlreadyDecided() from exc
        conn.execute("update source set tries = tries + 1, hits = hits + ? where id = ?",
                     (1 if action == "take" else 0, item["source_id"]))
        if action == "take":
            sp.add_to_playlist(playlist_id, [item["uri"]])
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def batch_summary(conn: sqlite3.Connection, batch_id: int) -> dict:
    counts = dict(conn.execute("select action, count(*) from decision where batch_id = ? group by action",
                               (batch_id,)).fetchall())
    top = conn.execute(
        "select bi.reason, count(*) as taken from decision d join batch_item bi "
        "on bi.batch_id = d.batch_id and bi.position = d.position "
        "where d.batch_id = ? and d.action = 'take' group by bi.reason order by taken desc, bi.reason limit 3",
        (batch_id,)).fetchall()
    return {"taken": counts.get("take", 0), "skipped": counts.get("skip", 0),
            "top_sources": [{"reason": r["reason"], "taken": r["taken"]} for r in top]}
