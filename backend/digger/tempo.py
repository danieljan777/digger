"""Tempo (BPM) i energia liczone lokalnie z 30-sekundowych próbek Deezera.

Spotify zablokował audio-features dla nowych aplikacji, a Deezer zwraca bpm=0,
więc mierzymy sami. Plik tymczasowy jest zawsze usuwany — audio nie jest przechowywane.
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import tempfile
import warnings

import numpy as np

from digger.deezer import pick_search_hit

log = logging.getLogger(__name__)
SR = 22050
HOP = 128
MIN_SECONDS = 10


def correct_octave(bpm: float, lo: float = 100.0, hi: float = 150.0) -> float:
    if lo <= bpm <= hi:
        return bpm
    if lo <= bpm * 2 <= hi:
        return bpm * 2
    if lo <= bpm / 2 <= hi:
        return bpm / 2
    return bpm


def _estimate_bpm(librosa, y: np.ndarray, sr: int) -> float:
    """Tempo z gęstej obwiedni onsetów, doprecyzowane średnim odstępem między uderzeniami.

    Sam tempogram przy hop=512 ma rozdzielczość ~3 BPM w okolicach 126 — za mało dla suwaka 122–135.
    """
    oenv = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP)
    rough = float(np.atleast_1d(librosa.feature.tempo(onset_envelope=oenv, sr=sr, hop_length=HOP))[0])
    _, beats = librosa.beat.beat_track(onset_envelope=oenv, sr=sr, hop_length=HOP, start_bpm=rough, units="time")
    gaps = np.diff(beats)
    if len(gaps) >= 8:
        med = float(np.median(gaps))
        inliers = gaps[np.abs(gaps - med) < 0.1 * med]
        if len(inliers) >= 8:
            return 60.0 / float(np.mean(inliers))
    return rough


def analyze_audio(data: bytes, suffix: str = ".mp3") -> tuple[float | None, float | None]:
    import librosa  # import leniwy: ładowanie librosy trwa kilka sekund

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    try:
        tmp.write(data)
        tmp.close()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            y, sr = librosa.load(tmp.name, sr=SR, mono=True)
        if len(y) < MIN_SECONDS * sr:
            return None, None
        bpm = _estimate_bpm(librosa, y, sr)
        energy = float(np.mean(librosa.feature.rms(y=y)))
        return round(correct_octave(bpm), 1), round(energy, 4)
    finally:
        try:
            tmp.close()
        finally:
            os.unlink(tmp.name)


def _find_preview(dz, row: sqlite3.Row) -> str | None:
    hit = dz.track_by_isrc(row["isrc"]) if row["isrc"] else None
    if not hit:
        artists = json.loads(row["artists_json"] or "[]")
        artist = artists[0]["name"] if artists else ""
        hit = pick_search_hit(dz.search_track(artist, row["title"] or ""), artist, row["duration_ms"])
    return (hit or {}).get("preview") or None


def ensure_tempo(conn: sqlite3.Connection, dz, raw, track_id: int) -> None:
    row = conn.execute("select * from track where id = ?", (track_id,)).fetchone()
    if row is None or row["bpm_status"] is not None:
        return
    bpm = energy = None
    try:
        preview = _find_preview(dz, row)
        if not preview:
            status = "missing"
        else:
            bpm, energy = analyze_audio(raw.get_bytes(preview), ".mp3")
            status = "ok" if bpm is not None else "missing"
    except Exception as exc:  # pobieranie lub dekodowanie — utwór zostaje, ale z nieznanym BPM
        log.warning("Analiza tempa nieudana dla utworu %s: %s", track_id, exc)
        status = "error"
    conn.execute("update track set bpm = ?, energy = ?, bpm_status = ? where id = ?", (bpm, energy, status, track_id))
    conn.commit()
