import pytest
from fastapi.testclient import TestClient

LOCAL = "http://127.0.0.1:8787"  # TrustedHostMiddleware wpuszcza tylko lokalne nazwy hosta

from digger.app import create_app
from digger.batches import new_batch, upsert_source, upsert_track
from digger.config import load_settings
from digger.db import connect
from digger.decisions import AlreadyDecided, batch_summary, ensure_stream_playlist, record_decision
from digger.http import ApiError
from fakes import FakeSpotify, sp_track


class FailingSpotify(FakeSpotify):
    def add_to_playlist(self, playlist_id, uris):
        raise ApiError(502, "https://api.spotify.com/v1/playlists/x/items")


class DevicesSpotify(FakeSpotify):
    def devices(self):
        return [{"id": "d1", "name": "Telefon", "is_active": False, "type": "Smartphone", "volume_percent": 50}]


def make_batch(conn, n=1, stream="electronic"):
    bid = new_batch(conn, stream, 122, 135)
    for pos in range(n):
        tid = upsert_track(conn, sp_track(f"t{pos + 1}", f"Song {pos}", f"Artist {pos}"))
        sid = upsert_source(conn, "similar", f"Seed{pos % 2}", stream)
        conn.execute("insert into batch_item(batch_id, position, track_id, source_id, reason) values (?,?,?,?,?)",
                     (bid, pos, tid, sid, f"podobny do Seed{pos % 2}"))
    conn.execute("update batch set status = 'ready' where id = ?", (bid,))
    conn.commit()
    return bid


@pytest.fixture
def fake_sp():
    return FakeSpotify()


@pytest.fixture
def batch_with_item(db):
    return make_batch(db), 0


def test_take_adds_once_and_updates_source(db, fake_sp, batch_with_item):
    record_decision(db, fake_sp, *batch_with_item, "take")
    with pytest.raises(AlreadyDecided):
        record_decision(db, fake_sp, *batch_with_item, "take")
    assert fake_sp.added == [("pl-electronic", ["spotify:track:t1"])]
    assert tuple(db.execute("select hits, tries from source").fetchone()) == (1, 1)


def test_skip_only_increments_tries(db, fake_sp, batch_with_item):
    record_decision(db, fake_sp, *batch_with_item, "skip")
    assert tuple(db.execute("select hits, tries from source").fetchone()) == (0, 1) and fake_sp.added == []


def test_playlist_created_once_per_stream(db, fake_sp):
    a = ensure_stream_playlist(db, fake_sp, "polish")
    b = ensure_stream_playlist(db, fake_sp, "polish")
    assert a == b and fake_sp.created == [("Digger · Polskie", "Wykopaliska z Diggera")]


def test_spotify_error_rolls_back(db, batch_with_item):
    with pytest.raises(ApiError):
        record_decision(db, FailingSpotify(), *batch_with_item, "take")
    assert db.execute("select count(*) from decision").fetchone()[0] == 0
    assert tuple(db.execute("select hits, tries from source").fetchone()) == (0, 0)


def test_unknown_position_and_action(db, fake_sp, batch_with_item):
    bid, _ = batch_with_item
    with pytest.raises(LookupError):
        record_decision(db, fake_sp, bid, 7, "take")
    with pytest.raises(ValueError):
        record_decision(db, fake_sp, bid, 0, "maybe")


def test_summary(db, fake_sp):
    bid = make_batch(db, n=4)
    for pos, action in enumerate(["take", "take", "skip", "take"]):
        record_decision(db, fake_sp, bid, pos, action)
    s = batch_summary(db, bid)
    assert s["taken"] == 3 and s["skipped"] == 1
    assert s["top_sources"] == [{"reason": "podobny do Seed1", "taken": 2}, {"reason": "podobny do Seed0", "taken": 1}]


# --- trasy -------------------------------------------------------------------

@pytest.fixture
def app_and_conn(tmp_path):
    settings = load_settings({"SPOTIFY_CLIENT_ID": "x", "MB_CONTACT": "https://x", "DIGGER_DB": str(tmp_path / "d.db")})
    sp = DevicesSpotify()
    app = create_app(settings, lambda: connect(settings.db_path), clients=(sp, None, None))
    return TestClient(app, base_url=LOCAL), connect(settings.db_path), sp


def test_decision_endpoint_409(app_and_conn):
    client, conn, _ = app_and_conn
    url = "/api/batches/%d/items/%d/decision" % (make_batch(conn), 0)
    assert client.post(url, json={"action": "take"}).status_code == 204
    assert client.post(url, json={"action": "take"}).status_code == 409


def test_decision_endpoint_404_and_422(app_and_conn):
    client, conn, _ = app_and_conn
    bid = make_batch(conn)
    assert client.post(f"/api/batches/{bid}/items/9/decision", json={"action": "take"}).status_code == 404
    assert client.post(f"/api/batches/{bid}/items/0/decision", json={"action": "maybe"}).status_code == 422


def test_decision_endpoint_502_on_spotify_error(app_and_conn, monkeypatch):
    client, conn, sp = app_and_conn
    monkeypatch.setattr(sp, "add_to_playlist", FailingSpotify().add_to_playlist)
    bid = make_batch(conn)
    r = client.post(f"/api/batches/{bid}/items/0/decision", json={"action": "take"})
    assert r.status_code == 502 and "Spotify" in r.json()["detail"]


def test_summary_endpoint(app_and_conn):
    client, conn, _ = app_and_conn
    bid = make_batch(conn, n=2)
    client.post(f"/api/batches/{bid}/items/0/decision", json={"action": "take"})
    assert client.get(f"/api/batches/{bid}/summary").json()["taken"] == 1


def test_player_play_and_devices(app_and_conn):
    client, _, sp = app_and_conn
    r = client.post("/api/player/play", json={"device_id": "d1", "uri": "spotify:track:t1", "position_ms": 140000})
    assert r.status_code == 204 and sp.played == [("d1", "spotify:track:t1", 140000)]
    assert client.get("/api/player/devices").json() == [{"id": "d1", "name": "Telefon", "is_active": False}]
