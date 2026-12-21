import pytest
from fastapi.testclient import TestClient

LOCAL = "http://127.0.0.1:8787"  # TrustedHostMiddleware wpuszcza tylko lokalne nazwy hosta

from digger.app import create_app
from digger.config import load_settings
from digger.db import connect
from fakes import FakeDeezer, FakeSpotify


@pytest.fixture
def client(tmp_path):
    settings = load_settings({"SPOTIFY_CLIENT_ID": "cid", "MB_CONTACT": "https://x",
                              "DIGGER_DB": str(tmp_path / "r.db")})
    dz = FakeDeezer(artists={"Tinlicker": {"id": 2, "albums": []}})
    app = create_app(settings, lambda: connect(settings.db_path), clients=(FakeSpotify(), dz, None))
    return TestClient(app, base_url=LOCAL)


def test_playlists_listed(client):
    assert client.get("/api/playlists").json() == [
        {"id": "seed", "name": "Wrapped kopia", "tracks": 1}, {"id": "own2", "name": "Moja", "tracks": 1}]


def test_import_then_artists_by_stream(client):
    res = client.post("/api/profile/import", json={"seed_playlist_id": "seed"}).json()
    assert res["known_tracks"] == 4
    names = [a["name"] for a in client.get("/api/artists", params={"stream": "electronic"}).json()]
    assert names[0] == "Tinlicker" and "Kaśka Sochacka" not in names
    polish = [a["name"] for a in client.get("/api/artists", params={"stream": "polish"}).json()]
    assert polish == ["Kaśka Sochacka"]


def test_patch_locks_stream(client):
    client.post("/api/profile/import", json={})
    aid = next(a["id"] for a in client.get("/api/artists", params={"stream": "polish"}).json())
    r = client.patch(f"/api/artists/{aid}", json={"stream": "excluded", "rap_unlocked": True})
    assert r.status_code == 200 and r.json()["stream"] == "excluded" and r.json()["rap_unlocked"] == 1
    client.post("/api/profile/import", json={})
    assert client.get("/api/artists", params={"stream": "excluded"}).json()[0]["id"] == aid


def test_patch_rejects_bad_stream(client):
    client.post("/api/profile/import", json={})
    aid = client.get("/api/artists", params={"stream": "polish"}).json()[0]["id"]
    assert client.patch(f"/api/artists/{aid}", json={"stream": "jazz"}).status_code == 422
    assert client.patch("/api/artists/99999", json={"stream": "polish"}).status_code == 404


def test_unassigned_filter(client):
    client.post("/api/profile/import", json={})
    names = [a["name"] for a in client.get("/api/artists", params={"stream": "unassigned"}).json()]
    assert "Kölsch" not in names  # minimal techno → electronic
