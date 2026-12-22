"""Pierwsze uruchomienie (Client ID z bazy), powrót z logowania i wylogowanie."""
import httpx
import pytest
from fastapi.testclient import TestClient

from digger.app import create_app
from digger.config import load_settings
from digger.db import connect
from digger.http import ApiError
from digger.spotify.auth import TokenStore

LOCAL = "http://127.0.0.1:8787"
CID = "0123456789abcdef0123456789abcdef"
CID2 = "f" * 32
TOKEN_URL = "https://accounts.spotify.com/api/token"
PROFILE_TABLES = ("auth", "artist", "track", "known_track", "source", "batch", "batch_item", "decision", "playlist")


def make(tmp_path, client_id="", clients=None):
    st = load_settings({"SPOTIFY_CLIENT_ID": client_id, "DIGGER_DB": str(tmp_path / "s.db")})
    client = TestClient(create_app(st, lambda: connect(st.db_path), clients=clients), base_url=LOCAL,
                        follow_redirects=False)
    return client, st, connect(st.db_path)


def connect_account(conn, st):
    TokenStore(conn, st).save({"access_token": "A", "refresh_token": "R", "expires_in": 3600})


# --- Client ID ---------------------------------------------------------------------

def test_status_without_client_id(tmp_path):
    client, _, _ = make(tmp_path)
    assert client.get("/api/auth/status").json() == {
        "connected": False, "configured": False, "client_id_locked": False,
        "redirect_uri": "http://127.0.0.1:8787/callback"}


def test_client_id_is_saved_used_and_survives_restart(tmp_path):
    client, _, _ = make(tmp_path)
    assert client.put("/api/auth/client-id", json={"client_id": f"  {CID} "}).status_code == 204
    assert f"client_id={CID}" in client.get("/api/auth/login").headers["location"]
    again, _, _ = make(tmp_path)
    assert again.get("/api/auth/status").json()["configured"] is True
    assert f"client_id={CID}" in again.get("/api/auth/login").headers["location"]


def test_saved_client_id_is_used_for_token_exchange(tmp_path, respx_mock):
    route = respx_mock.post(TOKEN_URL).mock(return_value=httpx.Response(
        200, json={"access_token": "A", "refresh_token": "R", "expires_in": 3600}))
    client, _, _ = make(tmp_path)
    client.put("/api/auth/client-id", json={"client_id": CID})
    state = httpx.URL(client.get("/api/auth/login").headers["location"]).params["state"]
    assert client.get("/callback", params={"code": "x", "state": state}).headers["location"] == "/"
    assert f"client_id={CID}".encode() in route.calls.last.request.content


@pytest.mark.parametrize("bad", ["", "abc", "g" * 32, CID + "0"])
def test_malformed_client_id_rejected(tmp_path, bad):
    client, _, _ = make(tmp_path)
    r = client.put("/api/auth/client-id", json={"client_id": bad})
    assert r.status_code == 422 and "32" in r.json()["detail"]


def test_environment_client_id_wins_and_is_locked(tmp_path):
    client, _, _ = make(tmp_path, client_id="z-env")
    assert client.get("/api/auth/status").json()["client_id_locked"] is True
    assert client.put("/api/auth/client-id", json={"client_id": CID}).status_code == 409


def test_changing_client_id_drops_old_tokens(tmp_path):
    client, st, conn = make(tmp_path)
    client.put("/api/auth/client-id", json={"client_id": CID})
    connect_account(conn, st)
    client.put("/api/auth/client-id", json={"client_id": CID})  # to samo ID: tokeny zostają
    assert client.get("/api/auth/status").json()["connected"] is True
    client.put("/api/auth/client-id", json={"client_id": CID2})
    assert client.get("/api/auth/status").json()["connected"] is False


# --- powrót z logowania: okno aplikacji nie ma paska adresu, więc zawsze wracamy na stronę ---

def test_login_without_client_id_goes_back_to_setup(tmp_path):
    client, _, _ = make(tmp_path)
    assert client.get("/api/auth/login").headers["location"] == "/?login=setup"


def test_denied_login_goes_back_to_page(tmp_path):
    client, _, _ = make(tmp_path, client_id=CID)
    r = client.get("/callback", params={"error": "access_denied", "state": "x"})
    assert (r.status_code, r.headers["location"]) == (302, "/?login=denied")


def test_bad_state_goes_back_to_page(tmp_path):
    client, _, _ = make(tmp_path, client_id=CID)
    assert client.get("/callback?code=x&state=zly").headers["location"] == "/?login=failed"


@pytest.mark.parametrize("reply", [httpx.Response(400, json={}), httpx.Response(500), httpx.ConnectError("x")])
def test_failed_token_exchange_goes_back_to_page(tmp_path, respx_mock, reply):
    respx_mock.post(TOKEN_URL).mock(side_effect=[reply])
    client, _, _ = make(tmp_path, client_id=CID)
    state = httpx.URL(client.get("/api/auth/login").headers["location"]).params["state"]
    assert client.get("/callback", params={"code": "x", "state": state}).headers["location"] == "/?login=failed"


class BlockedSpotify:
    def __init__(self, status):
        self.status = status

    def my_playlists(self):
        raise ApiError(self.status, "https://api.spotify.com/v1/me/playlists", "")


def test_account_not_on_the_list_gets_instruction(tmp_path):
    client, _, _ = make(tmp_path, client_id=CID, clients=(BlockedSpotify(403), None, None))
    r = client.get("/api/playlists")
    assert r.status_code == 403 and "User Management" in r.json()["detail"]


def test_other_spotify_errors_are_readable(tmp_path):
    client, _, _ = make(tmp_path, client_id=CID, clients=(BlockedSpotify(500), None, None))
    r = client.get("/api/playlists")
    assert r.status_code == 502 and "500" in r.json()["detail"]


# --- wylogowanie ----------------------------------------------------------------------

def fill_profile(conn, st, batch_status="ready"):
    connect_account(conn, st)
    conn.execute("insert into artist(id, name, stream) values (1, 'X', 'electronic')")
    conn.execute("insert into track(id, title) values (1, 'T')")
    conn.execute("insert into known_track values ('k', 's')")
    conn.execute("insert into source(id, type, value, stream) values (1, 'similar', 'X', 'electronic')")
    conn.execute("insert into batch(id, stream, status) values (1, 'electronic', ?)", (batch_status,))
    conn.execute("insert into batch_item values (1, 0, 1, 1, 'r')")
    conn.execute("insert into decision(batch_id, position, track_id, action) values (1, 0, 1, 'take')")
    conn.execute("insert into playlist values ('electronic', 'pl')")
    conn.execute("insert into settings values ('start_pct', '50')")
    conn.execute("insert into cache_http values ('c', '{}', 9999999999)")
    conn.commit()


def count(conn, table):
    return conn.execute(f"select count(*) from {table}").fetchone()[0]


def test_logout_wipes_profile_but_keeps_client_id_and_cache(tmp_path):
    client, st, conn = make(tmp_path)
    client.put("/api/auth/client-id", json={"client_id": CID})
    fill_profile(conn, st)
    assert client.post("/api/auth/logout", json={"confirm": True}).status_code == 204
    assert {t: count(conn, t) for t in PROFILE_TABLES} == dict.fromkeys(PROFILE_TABLES, 0)
    assert [r[0] for r in conn.execute("select key from settings")] == ["spotify_client_id"]
    assert count(conn, "cache_http") == 1
    s = client.get("/api/auth/status").json()
    assert s["connected"] is False and s["configured"] is True


def test_logout_refused_while_batch_is_building(tmp_path):
    client, st, conn = make(tmp_path, client_id=CID)
    fill_profile(conn, st, batch_status="building")
    r = client.post("/api/auth/logout", json={"confirm": True})
    assert r.status_code == 409 and count(conn, "artist") == 1 and count(conn, "auth") == 1


@pytest.mark.parametrize("kw", [
    {}, {"json": {}}, {"json": {"confirm": False}},
    {"content": b'{"confirm": true}', "headers": {"content-type": "text/plain"}},  # formularz z obcej strony
])
def test_logout_needs_confirmed_json(tmp_path, kw):
    client, st, conn = make(tmp_path, client_id=CID)
    fill_profile(conn, st)
    assert client.post("/api/auth/logout", **kw).status_code == 422 and count(conn, "artist") == 1


def test_login_lets_you_pick_another_account(tmp_path):
    client, _, _ = make(tmp_path, client_id=CID)
    assert "show_dialog=true" in client.get("/api/auth/login").headers["location"]


def test_ping_identifies_digger(tmp_path):
    client, _, _ = make(tmp_path)
    assert client.get("/api/ping").json() == {"app": "digger"}
