from digger.normalize import norm_key
from digger.profile import import_profile
from fakes import FakeSpotify


def test_import_weights_and_known(db):
    sp = FakeSpotify()
    res = import_profile(db, sp, seed_playlist_id="seed")
    assert res["known_tracks"] == sp.distinct_track_count
    for name in ("Tinlicker", "Kaśka Sochacka", "Nora En Pure", "Kölsch"):
        w = db.execute("select profile_weight from artist where name=?", (name,)).fetchone()[0]
        assert w == sp.expected_weight(name), name
    assert db.execute("select profile_weight from track where spotify_id='t_reborn'").fetchone()[0] == 10


def test_import_stores_known_keys_and_genres(db):
    import_profile(db, FakeSpotify(), seed_playlist_id=None)
    keys = {r[0] for r in db.execute("select norm_key from known_track")}
    assert norm_key(["Kölsch"], "Environ") in keys
    assert db.execute("select genres from artist where name='Tinlicker'").fetchone()[0] == '["melodic house"]'


def test_import_is_idempotent(db):
    sp = FakeSpotify()
    import_profile(db, sp, seed_playlist_id="seed")
    import_profile(db, sp, seed_playlist_id="seed")
    w = db.execute("select profile_weight from artist where name='Tinlicker'").fetchone()[0]
    assert w == sp.expected_weight("Tinlicker")
