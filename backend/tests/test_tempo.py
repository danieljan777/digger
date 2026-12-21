import io
import json
import tempfile

import numpy as np
import pytest
import soundfile as sf

from digger.tempo import analyze_audio, correct_octave, ensure_tempo

SR = 22050


def click_wav(bpm: float = 126, seconds: int = 20) -> bytes:
    y = np.zeros(SR * seconds, dtype=np.float32)
    for t in np.arange(0, seconds, 60 / bpm):
        y[int(t * SR): int(t * SR) + 200] = 0.9
    buf = io.BytesIO()
    sf.write(buf, y, SR, format="WAV")
    return buf.getvalue()


class Dz:
    def __init__(self, preview: str | None):
        self.preview = preview

    def track_by_isrc(self, isrc):
        return {"id": 1, "preview": self.preview} if isrc == "X" else None

    def search_track(self, artist, title):
        return [{"id": 2, "preview": self.preview, "artist": {"name": artist}}] if artist == "Tinlicker" else []


class Raw:
    def __init__(self, data: bytes | Exception):
        self.data = data
        self.urls: list[str] = []

    def get_bytes(self, url):
        self.urls.append(url)
        if isinstance(self.data, Exception):
            raise self.data
        return self.data


def add_track(db, *, isrc=None, artist="Tinlicker", title="Reborn", bpm_status=None):
    cur = db.execute("insert into track(spotify_id, isrc, title, artists_json, bpm_status) values (?,?,?,?,?)",
                     (f"s{np.random.randint(1e9)}", isrc, title, json.dumps([{"id": "a", "name": artist}]),
                      bpm_status))
    db.commit()
    return cur.lastrowid


def status(db, tid):
    return db.execute("select bpm_status, bpm, energy from track where id=?", (tid,)).fetchone()


def test_correct_octave():
    assert correct_octave(63.0) == 126.0 and correct_octave(252.0) == 126.0
    assert correct_octave(175.0) == 175.0 and correct_octave(128.0) == 128.0


def test_click_track_126_bpm():
    bpm, energy = analyze_audio(click_wav(), suffix=".wav")
    assert abs(bpm - 126) < 1.5 and energy > 0


def test_too_short_returns_none():
    buf = io.BytesIO()
    sf.write(buf, np.zeros(SR * 5, dtype=np.float32), SR, format="WAV")
    assert analyze_audio(buf.getvalue(), suffix=".wav") == (None, None)


def test_no_temp_files_left(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    analyze_audio(click_wav(), ".wav")
    with pytest.raises(Exception):
        analyze_audio(b"not audio", ".mp3")
    assert list(tmp_path.iterdir()) == []


def test_missing_preview_marks_missing(db):
    tid = add_track(db, isrc="X")
    ensure_tempo(db, Dz(preview=""), Raw(b""), tid)
    assert status(db, tid)["bpm_status"] == "missing"


def test_no_deezer_match_marks_missing(db):
    tid = add_track(db, isrc=None, artist="Nobody")
    ensure_tempo(db, Dz(preview="https://cdn/x.mp3"), Raw(b""), tid)
    assert status(db, tid)["bpm_status"] == "missing"


def test_garbage_audio_marks_error(db):
    tid = add_track(db, isrc="X")
    ensure_tempo(db, Dz(preview="https://cdn/x.mp3"), Raw(b"not audio"), tid)
    assert status(db, tid)["bpm_status"] == "error"


def test_download_failure_marks_error(db):
    tid = add_track(db, isrc="X")
    ensure_tempo(db, Dz(preview="https://cdn/x.mp3"), Raw(RuntimeError("boom")), tid)
    assert status(db, tid)["bpm_status"] == "error"


def test_success_by_search_and_stores_bpm(db, monkeypatch):
    import digger.tempo as tempo
    monkeypatch.setattr(tempo, "analyze_audio", lambda data, suffix=".mp3": (126.0, 0.2))
    tid = add_track(db, isrc=None)
    raw = Raw(b"mp3")
    ensure_tempo(db, Dz(preview="https://cdn/x.mp3"), raw, tid)
    row = status(db, tid)
    assert (row["bpm_status"], row["bpm"], row["energy"]) == ("ok", 126.0, 0.2) and raw.urls == ["https://cdn/x.mp3"]


def test_already_analyzed_is_skipped(db):
    tid = add_track(db, isrc="X", bpm_status="ok")
    raw = Raw(b"x")
    ensure_tempo(db, Dz(preview="https://cdn/x.mp3"), raw, tid)
    assert raw.urls == []
