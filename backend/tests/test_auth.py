import base64
import hashlib

import httpx
import pytest
from fastapi.testclient import TestClient

LOCAL = "http://127.0.0.1:8787"  # TrustedHostMiddleware wpuszcza tylko lokalne nazwy hosta

from digger.app import create_app
from digger.config import load_settings
from digger.db import connect
from digger.spotify.auth import NotConnected, TokenStore, authorize_url, make_pkce_pair

TOKEN_URL = "https://accounts.spotify.com/api/token"


@pytest.fixture
def settings(tmp_path):
    return load_settings({"SPOTIFY_CLIENT_ID": "cid", "MB_CONTACT": "https://x", "DIGGER_DB": str(tmp_path / "a.db")})


@pytest.fixture
def store_factory(db, settings):
    def make(now: float = 1000.0):
        clock = {"t": now}
        store = TokenStore(db, settings, now=lambda: clock["t"])
        return store, clock
    return make


@pytest.fixture
def app_client(settings):
    app = create_app(settings, lambda: connect(settings.db_path))
    return TestClient(app, base_url=LOCAL)


def test_pkce_pair_shape():
    v, c = make_pkce_pair()
    assert 43 <= len(v) <= 128 and "=" not in c
    assert c == base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()


def test_authorize_url_has_pkce_and_loopback(settings):
    u = authorize_url(settings, "st", "ch")
    assert "code_challenge_method=S256" in u and "redirect_uri=http%3A%2F%2F127.0.0.1%3A8787%2Fcallback" in u
    assert "client_id=cid" in u and "streaming" in u


def test_expired_token_is_refreshed(store_factory, respx_mock):
    route = respx_mock.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "NEW", "expires_in": 3600}))
    store, _ = store_factory(now=1000.0)
    store.save({"access_token": "OLD", "refresh_token": "R", "expires_in": 30})
    assert store.get_access_token() == "NEW" and route.call_count == 1
    assert store.get_access_token() == "NEW" and route.call_count == 1
    assert b"refresh_token=R" in route.calls.last.request.content


def test_fresh_token_not_refreshed(store_factory, respx_mock):
    route = respx_mock.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={}))
    store, _ = store_factory()
    store.save({"access_token": "A", "refresh_token": "R", "expires_in": 3600})
    assert store.get_access_token() == "A" and route.call_count == 0


def test_revoked_refresh_token_disconnects(store_factory, respx_mock):
    respx_mock.post(TOKEN_URL).mock(return_value=httpx.Response(400, json={"error": "invalid_grant"}))
    store, _ = store_factory(now=1000.0)
    store.save({"access_token": "OLD", "refresh_token": "R", "expires_in": 0})
    with pytest.raises(NotConnected):
        store.get_access_token()
    assert store.is_connected() is False


def test_no_tokens_not_connected(store_factory):
    store, _ = store_factory()
    assert store.is_connected() is False
    with pytest.raises(NotConnected):
        store.get_access_token()


def test_token_endpoint_refreshes(app_client, settings, respx_mock):
    respx_mock.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={"access_token": "NEW", "expires_in": 3600}))
    TokenStore(connect(settings.db_path), settings).save({"access_token": "OLD", "refresh_token": "R", "expires_in": 0})
    r = app_client.get("/api/auth/token")
    assert r.status_code == 200 and r.json()["access_token"] == "NEW"


def test_token_endpoint_401_when_disconnected(app_client):
    r = app_client.get("/api/auth/token")
    assert r.status_code == 401 and r.json()["detail"] == "Połącz ponownie ze Spotify"


def test_status_endpoint(app_client):
    assert app_client.get("/api/auth/status").json()["connected"] is False


def test_login_redirects_to_spotify(app_client):
    r = app_client.get("/api/auth/login", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"].startswith("https://accounts.spotify.com/authorize")


def test_callback_rejects_bad_state(app_client):
    r = app_client.get("/callback?code=x&state=zly", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, "/?login=failed")
