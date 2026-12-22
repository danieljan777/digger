import pytest
from fastapi.testclient import TestClient

LOCAL = "http://127.0.0.1:8787"  # TrustedHostMiddleware wpuszcza tylko lokalne nazwy hosta

from digger.app import create_app
from digger.config import load_settings
from digger.db import connect


def _client(tmp_path, dist):
    settings = load_settings({"SPOTIFY_CLIENT_ID": "x", "MB_CONTACT": "https://x", "DIGGER_DB": str(tmp_path / "d.db"),
                              "DIGGER_FRONTEND_DIST": str(dist)})
    return TestClient(create_app(settings, lambda: connect(settings.db_path), clients=(None, None, None)), base_url=LOCAL)


@pytest.fixture
def app_client_with_dist(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>Digger</title>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("nie dla przeglądarki", encoding="utf-8")
    return _client(tmp_path, dist)


def test_spa_fallback_and_api_priority(app_client_with_dist):
    c = app_client_with_dist
    assert c.get("/").text.startswith("<!doctype html")
    assert c.get("/cokolwiek").status_code == 200
    assert c.get("/cokolwiek").text.startswith("<!doctype html")
    assert c.get("/api/auth/status").headers["content-type"].startswith("application/json")


def test_static_files_served(app_client_with_dist):
    c = app_client_with_dist
    assert c.get("/assets/app.js").text == "console.log(1)"
    assert c.get("/favicon.svg").text == "<svg/>"


def test_unknown_api_is_json_404_not_spa(app_client_with_dist):
    r = app_client_with_dist.get("/api/nie-ma")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")


def test_no_path_traversal(app_client_with_dist):
    r = app_client_with_dist.get("/..%2Fsecret.txt")
    assert "nie dla przeglądarki" not in r.text


def test_missing_dist_is_fine(tmp_path):
    c = _client(tmp_path, tmp_path / "brak")
    assert c.get("/").status_code == 404
    assert c.get("/api/auth/status").status_code == 200
