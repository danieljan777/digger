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
