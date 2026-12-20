from digger.streams import classify_artist, classify_profile, seed_artists, seed_tracks
from fakes import FakeDeezer


def add_artist(db, name, *, stream=None, is_rap=0, weight=0.0, stream_locked=0, rap_unlocked=0, genres="[]"):
    cur = db.execute(
        "insert into artist(name, stream, is_rap, profile_weight, stream_locked, rap_unlocked, genres, spotify_id) "
        "values (?,?,?,?,?,?,?,?)", (name, stream, is_rap, weight, stream_locked, rap_unlocked, genres, f"id_{name}"))
    db.commit()
    return cur.lastrowid


def add_track(db, title, artist, weight):
    import json
    db.execute("insert into track(spotify_id, title, artists_json, profile_weight) values (?,?,?,?)",
               (f"t_{title}", title, json.dumps([{"id": f"id_{artist}", "name": artist}]), weight))
    db.commit()


def test_classify_cases():
    assert classify_artist(["melodic house"], [], "Tinlicker", []) == ("electronic", False)
    assert classify_artist(["polish hip hop"], [], "Kuban", []) == ("polish", True)
    assert classify_artist(["polish indie"], [], "Kaśka Sochacka", []) == ("polish", False)
    assert classify_artist(["polish electronic", "melodic techno"], [], "X", []) == ("electronic", False)
    assert classify_artist([], [], "Fukaj", ["Zabiorę Cię Tam"]) == ("polish", False)
    assert classify_artist([], ["Rap/Hip Hop"], "Y", ["Łąka"]) == ("polish", True)
    assert classify_artist([], ["Dance"], "Z", []) == ("electronic", False)
    assert classify_artist([], [], "Unknown", ["Song"]) == (None, False)


def test_rap_artist_not_a_seed(db):
    add_artist(db, "Kuban", stream="polish", is_rap=1, weight=9)
    add_artist(db, "Fukaj", stream="polish", is_rap=0, weight=3)
    assert [r["name"] for r in seed_artists(db, "polish")] == ["Fukaj"]


def test_unlocked_rap_artist_is_seed(db):
    add_artist(db, "Kuban", stream="polish", is_rap=1, weight=9, rap_unlocked=1)
    assert [r["name"] for r in seed_artists(db, "polish")] == ["Kuban"]


def test_seed_artists_sorted_and_limited(db):
    for i in range(20):
        add_artist(db, f"A{i}", stream="electronic", weight=float(i))
    add_artist(db, "Zero", stream="electronic", weight=0)
    seeds = seed_artists(db, "electronic")
    assert len(seeds) == 15 and seeds[0]["name"] == "A19"


def test_seed_tracks_follow_stream_and_rap(db):
    add_artist(db, "Tinlicker", stream="electronic", weight=5)
    add_artist(db, "Kuban", stream="polish", is_rap=1, weight=5)
    add_artist(db, "Fukaj", stream="polish", weight=5)
    add_track(db, "Reborn", "Tinlicker", 10)
    add_track(db, "budzi mnie wiatr", "Kuban", 8)
    add_track(db, "Zabiorę Cię Tam", "Fukaj", 3)
    assert [r["title"] for r in seed_tracks(db, "electronic")] == ["Reborn"]
    assert [r["title"] for r in seed_tracks(db, "polish")] == ["Zabiorę Cię Tam"]


def test_classify_profile_uses_deezer_genres(db):
    add_artist(db, "Kuban", weight=4, genres='["polish hip hop"]')
    add_artist(db, "Tinlicker", weight=4, genres='["melodic house"]')
    dz = FakeDeezer(artists={"Kuban": {"id": 1, "albums": [11]}, "Tinlicker": {"id": 2, "albums": []}},
                    album_genres={11: ["Rap/Hip Hop"]})
    add_track(db, "budzi mnie wiatr", "Kuban", 4)
    classify_profile(db, dz)
    rows = {r["name"]: (r["stream"], r["is_rap"], r["deezer_id"]) for r in db.execute("select * from artist")}
    assert rows["Kuban"] == ("polish", 1, 1) and rows["Tinlicker"] == ("electronic", 0, 2)


def test_unknown_artist_left_unassigned(db):
    add_artist(db, "Nobody", weight=1)
    classify_profile(db, FakeDeezer())
    assert db.execute("select stream from artist where name='Nobody'").fetchone()[0] is None


def test_locked_artist_not_reclassified(db):
    add_artist(db, "Fukaj", stream="electronic", stream_locked=1)
    classify_profile(db, FakeDeezer())
    assert db.execute("select stream from artist where name='Fukaj'").fetchone()[0] == "electronic"
