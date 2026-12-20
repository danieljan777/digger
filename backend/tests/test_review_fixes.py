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
