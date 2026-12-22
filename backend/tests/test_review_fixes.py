"""Regresje z końcowego przeglądu gałęzi."""
import pytest

from digger.app import AppState
from digger.config import load_settings
from digger.db import connect
from digger.decisions import record_decision
from digger.http import ApiError
from digger.normalize import norm_key, strip_version
from fakes import FakeSpotify
from test_decisions import make_batch


# --- 1. odświeżenie tokenu nie może zatwierdzić połowy decyzji ---------------------

class CommittingThenFailingSpotify(FakeSpotify):
    """add_to_playlist, które po drodze robi commit (jak odświeżenie tokenu na wspólnym połączeniu), a potem pada."""
    def __init__(self, conn):
        super().__init__()
        self.conn = conn

    def add_to_playlist(self, playlist_id, uris):
        self.conn.commit()
        raise ApiError(502, "https://api.spotify.com/v1/playlists/x/items")


def test_failed_take_leaves_no_decision_even_if_something_commits(db):
    bid = make_batch(db)
    with pytest.raises(ApiError):
        record_decision(db, CommittingThenFailingSpotify(db), bid, 0, "take")
    assert db.execute("select count(*) from decision").fetchone()[0] == 0
    assert tuple(db.execute("select hits, tries from source").fetchone()) == (0, 0)


def test_token_store_has_its_own_connection(tmp_path):
    settings = load_settings({"SPOTIFY_CLIENT_ID": "x", "MB_CONTACT": "https://x", "DIGGER_DB": str(tmp_path / "d.db")})
    state = AppState(settings, lambda: connect(settings.db_path))
    assert state.store.conn is not state.conn


# --- 2. oceniony utwór nie wraca w innej wersji ---------------------------------------

@pytest.mark.parametrize("action", ["take", "skip"])
def test_decision_marks_song_as_known(db, action):
    bid = make_batch(db)
    record_decision(db, FakeSpotify(), bid, 0, action)
    key = norm_key(["Artist 0"], "Song 0 (Extended Mix)")
    assert db.execute("select 1 from known_track where norm_key = ?", (key,)).fetchone()


# --- 3. „feat.” tylko jako osobne słowo ------------------------------------------------

@pytest.mark.parametrize("title, expected", [
    ("Lift Me Up", "Lift Me Up"),
    ("Left Behind", "Left Behind"),
    ("Drift Away", "Drift Away"),
    ("Defeat Me", "Defeat Me"),
    ("Soft Love - Extended Mix", "Soft Love"),
    ("Song (feat. Jane Doe)", "Song"),
    ("Song (Ft. Jane-Doe)", "Song"),
    ("Song [featuring X]", "Song"),
    ("Song feat. Jane Doe - Extended Mix", "Song"),
    ("Song ft. X (Original Mix)", "Song"),
])
def test_strip_version_feat_boundaries(title, expected):
    assert strip_version(title) == expected


def test_different_songs_keep_different_keys():
    assert norm_key(["A"], "Lift Me Up") != norm_key(["A"], "Lift Off")


# --- 4. limity porcji obowiązują łącznie dla fazy A i B --------------------------------
# --- 10. wykluczony artysta nigdy nie wraca -------------------------------------------

import digger.batches as batches  # noqa: E402
from digger.batches import build_batch, get_batch, new_batch  # noqa: E402
from digger.ranking import compose_batch  # noqa: E402
from fakes import cand  # noqa: E402
from test_batches import TODAY, ctx, fake_sources, settings  # noqa: E402,F401


def test_compose_counts_already_chosen_tracks():
    already = [cand("X", "x0"), cand("X", "x1")]
    out = compose_batch([cand("X", "x2"), cand("X", "x3"), cand("Y", "y0")], weights={}, size=5, stream="polish",
                        bpm_of=lambda _: None, today=TODAY, already=already)
    assert [c.track["artists"][0]["name"] for c in out] == ["Y"]


def test_batch_never_has_more_than_two_per_artist(db, ctx, monkeypatch):
    monkeypatch.setattr(batches, "from_similar",
                        lambda *a, **k: (cand("Same", f"s{i}", source_value="Tinlicker") for i in range(12)))
    bid = new_batch(db, "electronic", 122, 135)
    build_batch(ctx, bid)
    names = [i["track"]["artists"][0] for i in get_batch(db, bid)["items"]]
    assert names.count("Same") <= 2


def test_batch_has_at_most_three_unknown_bpm(db, ctx, monkeypatch):
    def no_tempo(conn, dz, raw, track_id):
        conn.execute("update track set bpm_status = 'missing' where id = ?", (track_id,))
        conn.commit()
    monkeypatch.setattr(batches, "ensure_tempo", no_tempo)
    bid = new_batch(db, "electronic", 122, 135)
    build_batch(ctx, bid)
    assert sum(1 for i in get_batch(db, bid)["items"] if i["track"]["bpm"] is None) <= 3


def test_excluded_artist_never_offered(db, ctx, monkeypatch):
    db.execute("insert into artist(name, spotify_id, stream, profile_weight) values ('Banned', 'sp_b', 'excluded', 0)")
    db.commit()
    monkeypatch.setattr(batches, "from_similar", lambda *a, **k: iter(
        [cand("Banned", f"b{i}", source_value="Tinlicker") for i in range(5)]
        + [cand(f"Ok{i}", "ok", source_value="Tinlicker") for i in range(5)]))
    bid = new_batch(db, "electronic", 122, 135)
    build_batch(ctx, bid)
    assert all("Banned" not in i["track"]["artists"] for i in get_batch(db, bid)["items"])


# --- 5. bardzo długi Retry-After nie zawiesza aplikacji ------------------------------
# --- 7. błędy Deezera w treści 200 nie trafiają do cache; jeden limiter na host; jedna porcja naraz

import httpx  # noqa: E402
from fastapi.testclient import TestClient

LOCAL = "http://127.0.0.1:8787"  # TrustedHostMiddleware wpuszcza tylko lokalne nazwy hosta  # noqa: E402

from digger.app import create_app  # noqa: E402
from digger.deezer import deezer_body_error  # noqa: E402
from digger.http import ApiClient  # noqa: E402


def test_long_retry_after_raises_instead_of_sleeping(client_factory, respx_mock):
    respx_mock.get("https://api.test/x").mock(return_value=httpx.Response(429, headers={"Retry-After": "3600"}))
    c, sleeps = client_factory()
    with pytest.raises(ApiError) as e:
        c.get_json("/x")
    assert e.value.status == 429 and sleeps == []


def test_deezer_quota_error_is_retried_and_never_cached(client_factory, respx_mock):
    route = respx_mock.get("https://api.test/x").mock(side_effect=[
        httpx.Response(200, json={"error": {"type": "Exception", "message": "Quota limit exceeded", "code": 4}}),
        httpx.Response(200, json={"data": [1]}),
        httpx.Response(200, json={"data": [2]})])
    c, sleeps = client_factory(cache_ttl_s=3600, body_error=deezer_body_error)
    assert c.get_json("/x") == {"data": [1]} and len(sleeps) == 1
    assert c.get_json("/x") == {"data": [1]} and route.call_count == 2  # dobra odpowiedź z cache


def test_deezer_other_error_raises_and_is_not_cached(client_factory, respx_mock):
    route = respx_mock.get("https://api.test/y").mock(side_effect=[
        httpx.Response(200, json={"error": {"type": "Exception", "message": "boom", "code": 100}}),
        httpx.Response(200, json={"data": [3]})])
    c, _ = client_factory(cache_ttl_s=3600, body_error=deezer_body_error)
    with pytest.raises(ApiError):
        c.get_json("/y")
    assert c.get_json("/y") == {"data": [3]} and route.call_count == 2


def test_deezer_no_data_is_a_normal_answer(client_factory, respx_mock):
    body = {"error": {"type": "DataException", "message": "no data", "code": 800}}
    respx_mock.get("https://api.test/z").mock(return_value=httpx.Response(200, json=body))
    c, _ = client_factory(cache_ttl_s=3600, body_error=deezer_body_error)
    assert c.get_json("/z") == body


def test_clients_for_same_host_share_the_rate_limit(db, respx_mock):
    respx_mock.get("https://shared.test/x").mock(return_value=httpx.Response(200, json={}))
    s1, s2 = [], []
    a = ApiClient(db, base_url="https://shared.test", min_interval_s=5, sleep=s1.append)
    b = ApiClient(db, base_url="https://shared.test", min_interval_s=5, sleep=s2.append)
    a.get_json("/x")
    b.get_json("/x")
    assert s1 == [] and len(s2) == 1 and s2[0] > 4


def _app(tmp_path):
    st = load_settings({"SPOTIFY_CLIENT_ID": "x", "MB_CONTACT": "https://x", "DIGGER_DB": str(tmp_path / "a.db")})
    return st, lambda: create_app(st, lambda: connect(st.db_path), clients=(None, None, None))


def test_only_one_batch_builds_at_a_time(tmp_path):
    st, make = _app(tmp_path)
    client = TestClient(make(), base_url=LOCAL)
    conn = connect(st.db_path)
    conn.execute("insert into batch(stream, status, bpm_min, bpm_max, notes, created_at) "
                 "values ('electronic', 'building', 122, 135, '', '2026-12-20')")
    conn.commit()
    assert client.post("/api/batches", json={"stream": "polish"}).status_code == 409


def test_batches_left_building_are_failed_on_startup(tmp_path):
    st, make = _app(tmp_path)
    conn = connect(st.db_path)
    conn.execute("insert into batch(stream, status, bpm_min, bpm_max, notes, created_at) "
                 "values ('electronic', 'building', 122, 135, '', '2026-12-20')")
    conn.commit()
    make()
    assert conn.execute("select status from batch").fetchone()[0] == "failed"


# --- 6. katalog Spotify z cache; źródła nie są drenowane do końca --------------------

from digger.spotify.api import SpotifyApi  # noqa: E402


def test_spotify_catalog_search_is_cached(client_factory, respx_mock):
    route = respx_mock.get("https://sp.test/search").mock(
        return_value=httpx.Response(200, json={"tracks": {"items": [{"id": "a"}]}}))
    c, _ = client_factory(base_url="https://sp.test")
    sp = SpotifyApi(c)
    sp.search_tracks('artist:"X" track:"Y"')
    assert sp.search_tracks('artist:"X" track:"Y"') == [{"id": "a"}] and route.call_count == 1


def test_spotify_user_data_is_not_cached(client_factory, respx_mock):
    route = respx_mock.get("https://sp.test/me/top/artists").mock(return_value=httpx.Response(200, json={"items": []}))
    c, _ = client_factory(base_url="https://sp.test")
    sp = SpotifyApi(c)
    sp.top_artists("short_term")
    sp.top_artists("short_term")
    assert route.call_count == 2


def test_collect_stops_pulling_after_limit(db, ctx):
    pulled = []

    def endless():
        i = 0
        while True:
            pulled.append(i)
            yield cand(f"E{i}", "t")
            i += 1
    b = batches._Builder(ctx, new_batch(db, "electronic", 122, 135))
    got = b.collect("similar", endless, limit=7)
    assert len(got) == 7 and len(pulled) == 7


# --- 8. trafienie z wyszukiwarki Deezera musi pasować artystą i długością ----------------

import json as _json  # noqa: E402

from digger.batches import ensure_label  # noqa: E402
from digger.tempo import ensure_tempo  # noqa: E402


class SearchOnlyDz:
    def __init__(self, hits):
        self.hits = hits
        self.albums_asked = []

    def track_by_isrc(self, isrc):
        return None

    def search_track(self, artist, title):
        return self.hits

    def album(self, album_id):
        self.albums_asked.append(album_id)
        return {"id": album_id, "label": "Zła Wytwórnia"}


class RecordingRaw:
    def __init__(self):
        self.urls = []

    def get_bytes(self, url):
        self.urls.append(url)
        return b"mp3"


def _track(db, duration_ms=300_000):
    cur = db.execute("insert into track(spotify_id, title, artists_json, duration_ms) values ('s1', 'Reborn', ?, ?)",
                     (_json.dumps([{"id": "a", "name": "Tinlicker"}]), duration_ms))
    db.commit()
    return cur.lastrowid


@pytest.mark.parametrize("hit", [
    {"id": 1, "preview": "https://cdn/x.mp3", "artist": {"name": "Cover Band"}, "duration": 300, "album": {"id": 9}},
    {"id": 1, "preview": "https://cdn/x.mp3", "artist": {"name": "Tinlicker"}, "duration": 200, "album": {"id": 9}},
])
def test_unverified_deezer_hit_gives_missing_tempo(db, hit):
    tid = _track(db)
    raw = RecordingRaw()
    ensure_tempo(db, SearchOnlyDz([hit]), raw, tid)
    assert db.execute("select bpm_status from track where id=?", (tid,)).fetchone()[0] == "missing"
    assert raw.urls == []


def test_verified_deezer_hit_is_used(db, monkeypatch):
    import digger.tempo as tempo
    monkeypatch.setattr(tempo, "analyze_audio", lambda data, suffix=".mp3": (126.0, 0.2))
    tid = _track(db)
    hits = [{"id": 1, "preview": "https://cdn/wrong.mp3", "artist": {"name": "Cover Band"}, "duration": 300},
            {"id": 2, "preview": "https://cdn/x.mp3", "artist": {"name": "TINLICKER"}, "duration": 301}]
    raw = RecordingRaw()
    ensure_tempo(db, SearchOnlyDz(hits), raw, tid)
    assert raw.urls == ["https://cdn/x.mp3"]


def test_unverified_deezer_hit_gives_no_label(db):
    tid = _track(db)
    dz = SearchOnlyDz([{"id": 1, "artist": {"name": "Cover Band"}, "duration": 300, "album": {"id": 9}}])
    ensure_label(db, dz, tid)
    assert db.execute("select label from track where id=?", (tid,)).fetchone()[0] is None and dz.albums_asked == []


# --- 9. DNS rebinding: obca nazwa hosta nie dostaje się do API --------------------------

def test_foreign_host_header_is_rejected(tmp_path):
    _, make = _app(tmp_path)
    client = TestClient(make(), base_url="http://127.0.0.1:8787")
    assert client.get("/api/auth/status").status_code == 200
    assert client.get("/api/auth/status", headers={"host": "localhost:5173"}).status_code == 200
    assert client.get("/api/auth/status", headers={"host": "evil.example:8787"}).status_code == 400


# --- praca w tle nie może zagłodzić odtwarzania: niski priorytet wątku porcji, mało wątków obliczeń ---

import os  # noqa: E402
import threading  # noqa: E402


@pytest.mark.skipif(not hasattr(os, "PRIO_PROCESS"), reason="obniżanie priorytetu wątku działa tylko na POSIX")
def test_batch_thread_runs_at_low_priority(db, ctx, monkeypatch):
    calls = []
    monkeypatch.setattr(os, "setpriority", lambda which, who, prio: calls.append((which, who, prio)), raising=False)
    done = threading.Event()
    monkeypatch.setattr(batches, "build_batch", lambda c, bid: done.set())

    class State:
        conn = db
        settings = ctx.settings

        def conn_factory(self):
            return connect(ctx.settings.db_path)

        def clients_for(self, conn):
            return None, None, None, None
    batches.start_batch(State(), "electronic", 122, 135)
    assert done.wait(5)
    assert calls and calls[0][0] == os.PRIO_PROCESS and calls[0][2] >= 10


def test_numeric_libs_limited_to_few_threads():
    import digger  # noqa: F401
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMBA_NUM_THREADS"):
        assert int(os.environ[var]) <= 2
