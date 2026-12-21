import threading
import time
from datetime import date

import pytest
from fastapi.testclient import TestClient

LOCAL = "http://127.0.0.1:8787"  # TrustedHostMiddleware wpuszcza tylko lokalne nazwy hosta

import digger.batches as batches
from digger.app import create_app
from digger.batches import build_batch, get_batch, new_batch
from digger.config import load_settings
from digger.db import connect
from digger.http import ApiError
from digger.sources import SourceContext
from fakes import cand

TODAY = date(2026, 12, 20)


def gen(prefix, n, source_type, value="S"):
    def _gen(*args, **kwargs):
        for i in range(n):
            yield cand(f"{prefix}{i}", f"{prefix} song {i}", source_type=source_type, source_value=value)
    return _gen


@pytest.fixture
def settings(tmp_path):
    return load_settings({"SPOTIFY_CLIENT_ID": "x", "MB_CONTACT": "https://x", "DIGGER_DB": str(tmp_path / "b.db")})


@pytest.fixture
def fake_sources(monkeypatch):
    monkeypatch.setattr(batches, "from_favorites_new", gen("Fav", 3, "fav_new"))
    monkeypatch.setattr(batches, "from_similar", gen("Sim", 12, "similar", "Tinlicker"))
    monkeypatch.setattr(batches, "from_labels", gen("Lab", 10, "label", "Anjunadeep"))
    monkeypatch.setattr(batches, "from_remixers", gen("Rmx", 5, "remixer", "Marsh"))
    monkeypatch.setattr(batches, "from_two_hop", gen("Two", 5, "two_hop", "YOTTO"))

    def fake_tempo(conn, dz, raw, track_id):
        conn.execute("update track set bpm = 126, bpm_status = 'ok' where id = ?", (track_id,))
        conn.commit()
    monkeypatch.setattr(batches, "ensure_tempo", fake_tempo)
    monkeypatch.setattr(batches, "ensure_label", lambda conn, dz, track_id: None)


@pytest.fixture
def ctx(db, settings, fake_sources):
    for i, name in enumerate(["Tinlicker", "Nora En Pure", "YOTTO"]):
        db.execute("insert into artist(name, spotify_id, stream, profile_weight) values (?, ?, 'electronic', ?)",
                   (name, f"sp_{name}", 5 - i))
    db.commit()
    return SourceContext(conn=db, sp=None, dz=None, mb=None, raw=None, settings=settings, today=TODAY)


class Gate:
    def __init__(self):
        self.started, self.go = threading.Event(), threading.Event()

    def wait_started(self):
        assert self.started.wait(5)

    def release(self):
        self.go.set()


@pytest.fixture
def slow_phase_b(monkeypatch, fake_sources):
    gate = Gate()

    def slow_labels(*args, **kwargs):
        gate.started.set()
        gate.go.wait(5)
        yield from gen("Lab", 10, "label", "Anjunadeep")()
    monkeypatch.setattr(batches, "from_labels", slow_labels)
    return gate


def test_phase_a_visible_while_building(db, ctx, slow_phase_b):
    bid = new_batch(db, "electronic", 122, 135)
    t = threading.Thread(target=build_batch, args=(ctx, bid))
    t.start()
    slow_phase_b.wait_started()
    b = get_batch(db, bid)
    assert b["status"] == "building" and 1 <= len(b["items"]) <= 5
    slow_phase_b.release()
    t.join(5)
    b = get_batch(db, bid)
    assert b["status"] == "ready" and len(b["items"]) == 20


def test_source_failure_noted_not_fatal(db, ctx, monkeypatch):
    def boom(*a, **k):
        raise ApiError(503, "https://musicbrainz.org/ws/2/label")
        yield  # pragma: no cover
    monkeypatch.setattr(batches, "from_labels", boom)
    bid = new_batch(db, "electronic", 122, 135)
    build_batch(ctx, bid)
    b = get_batch(db, bid)
    assert b["status"] == "ready" and "brak źródła: wytwórnie (MusicBrainz 503)" in b["notes"] and len(b["items"]) > 0


def test_items_have_reason_and_unique_tracks(db, ctx):
    bid = new_batch(db, "electronic", 122, 135)
    build_batch(ctx, bid)
    items = get_batch(db, bid)["items"]
    assert len(items) == 20 and all(i["reason"] for i in items)
    assert len({i["track"]["spotify_id"] for i in items}) == len(items)
    assert [i["position"] for i in items] == list(range(20))
    assert items[0]["track"]["bpm"] == 126 and items[0]["decision"] is None


def test_known_tracks_never_offered(db, ctx):
    from digger.normalize import norm_key
    db.execute("insert into known_track(norm_key, spotify_id) values (?, 'k')", (norm_key(["Sim0"], "Sim0 song 0"),))
    db.commit()
    bid = new_batch(db, "electronic", 122, 135)
    build_batch(ctx, bid)
    assert "Sim0 song 0" not in {i["track"]["title"] for i in get_batch(db, bid)["items"]}


def test_polish_batch_skips_labels_and_tempo(db, ctx, monkeypatch):
    calls = []
    monkeypatch.setattr(batches, "from_labels", lambda *a, **k: calls.append("labels") or iter(()))
    monkeypatch.setattr(batches, "ensure_tempo", lambda *a: calls.append("tempo"))
    db.execute("update artist set stream = 'polish'")
    db.commit()
    bid = new_batch(db, "polish", 122, 135)
    build_batch(ctx, bid)
    assert calls == [] and get_batch(db, bid)["status"] == "ready"


def test_unhandled_error_marks_failed(db, ctx, monkeypatch):
    monkeypatch.setattr(batches, "compose_batch", lambda *a, **k: 1 / 0)
    bid = new_batch(db, "electronic", 122, 135)
    build_batch(ctx, bid)
    b = get_batch(db, bid)
    assert b["status"] == "failed" and "ZeroDivisionError" in b["notes"]


def test_empty_batch_is_ready_with_no_items(db, ctx, monkeypatch):
    for name in ("from_favorites_new", "from_similar", "from_labels", "from_remixers", "from_two_hop"):
        monkeypatch.setattr(batches, name, lambda *a, **k: iter(()))
    bid = new_batch(db, "electronic", 122, 135)
    build_batch(ctx, bid)
    b = get_batch(db, bid)
    assert b["status"] == "ready" and b["items"] == []


# --- trasy -------------------------------------------------------------------

@pytest.fixture
def app_client(settings, fake_sources):
    app = create_app(settings, lambda: connect(settings.db_path), clients=(None, None, None))
    conn = connect(settings.db_path)
    conn.execute("insert into artist(name, spotify_id, stream, profile_weight) values ('T', 'sp_T', 'electronic', 5)")
    conn.commit()
    return TestClient(app, base_url=LOCAL)


def test_settings_defaults_and_validation(app_client):
    assert app_client.get("/api/settings").json() == {"start_pct": 35, "bpm_min": 122, "bpm_max": 135}
    assert app_client.put("/api/settings", json={"start_pct": 80, "bpm_min": 122, "bpm_max": 135}).status_code == 422
    assert app_client.put("/api/settings", json={"start_pct": 30, "bpm_min": 130, "bpm_max": 125}).status_code == 422
    assert app_client.put("/api/settings", json={"start_pct": 40, "bpm_min": 124, "bpm_max": 130}).status_code == 200
    assert app_client.get("/api/settings").json() == {"start_pct": 40, "bpm_min": 124, "bpm_max": 130}


def test_batch_route_builds_in_background(app_client):
    bid = app_client.post("/api/batches", json={"stream": "electronic"}).json()["id"]
    deadline = time.time() + 5
    while time.time() < deadline:
        b = app_client.get(f"/api/batches/{bid}").json()
        if b["status"] != "building":
            break
        time.sleep(0.05)
    assert b["status"] == "ready" and len(b["items"]) == 20 and b["bpm_min"] == 122


def test_batch_route_rejects_bad_stream_and_missing(app_client):
    assert app_client.post("/api/batches", json={"stream": "excluded"}).status_code == 422
    assert app_client.get("/api/batches/999").status_code == 404
