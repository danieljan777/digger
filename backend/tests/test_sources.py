import json
from datetime import date

import pytest

from digger.config import load_settings
from digger.http import ApiError
from digger.sources import (SourceContext, from_favorites_new, from_labels, from_remixers, from_similar,
                            from_two_hop, months_ago, release_tracks)
from fakes import CatalogSpotify, FakeDeezer, FakeMb, sp_track

TODAY = date(2026, 12, 20)


def seed(name, deezer_id=None):
    return {"name": name, "spotify_id": f"sp_{name}", "deezer_id": deezer_id}


def seed_track(title, artist, isrc=None, extra=()):
    arts = [{"id": f"sp_{artist}", "name": artist}] + [{"id": f"sp_{n}", "name": n} for n in extra]
    return {"title": title, "isrc": isrc, "artists_json": json.dumps(arts)}


def settings(**kw):
    env = {"SPOTIFY_CLIENT_ID": "x", "MB_CONTACT": "https://x"}
    env.update(kw)
    return load_settings(env)


@pytest.fixture
def catalog():
    return CatalogSpotify({
        "Tinlicker": {"genres": ["melodic house"], "albums": [("t_new", "Reborn", "2026-11-01", ["Reborn"]),
                                                              ("t_old", "Old", "2025-01-10", ["Old"])]},
        "YOTTO": {"albums": [("y_new", "Night", "2026-10-01", ["Night (Extended Mix)", "Night - Radio Edit"]),
                             ("y_mid", "Mid", "2025-06", ["Mid"]),
                             ("y_old", "Older", "2024-01-05", ["Older"]),
                             ("y_older", "Oldest", "2019", ["Oldest"])]},
        "Nora En Pure": {"albums": [("n_new", "Fresh", "2026-09-01", ["Fresh"])]},
        "Layton Giordani": {"albums": [("l_new", "Live", "2026-08-01", ["Live"])]},
        "Marsh": {"albums": [("m_new", "Lailonie", "2026-07-01", ["Lailonie"])]},
        "Raper X": {"genres": ["polish hip hop"], "albums": [("r_new", "Bit", "2026-10-01", ["Bit"])]},
        "Daria": {"genres": ["polish pop"], "albums": [("d_new", "Wiatr", "2026-10-01", ["Wiatr"])]},
        "Artist L": {"albums": [("al_new", "Some Single", "2026-11-01", ["Some Single", "Some Single - Edit"])]},
    })


@pytest.fixture
def deezer():
    dz = FakeDeezer(artists={
        "Tinlicker": {"id": 1, "related": ["YOTTO", "Nora En Pure"]},
        "YOTTO": {"id": 2, "related": ["Marsh", "Tinlicker"]},
        "Nora En Pure": {"id": 3, "related": []},
        "Marsh": {"id": 4, "related": []},
        "Layton Giordani": {"id": 5, "related": []},
        "Fukaj": {"id": 6, "related": ["Raper X", "Daria"]},
        "Raper X": {"id": 7, "albums": [70]},
        "Daria": {"id": 8, "albums": [80]},
    }, album_genres={70: ["Rap/Hip Hop"], 80: ["Pop"]})
    dz.tracks_by_isrc["GBENL2504614"] = {"id": 9, "album": {"id": 864556402}}
    dz.albums[864556402] = {"id": 864556402, "label": "[PIAS] Électronique"}
    return dz


@pytest.fixture
def ctx(db, catalog, deezer):
    db.execute("insert into artist(name, spotify_id, profile_weight, stream) values "
               "('Tinlicker', 'sp_Tinlicker', 5, 'electronic'), ('Nora En Pure', 'sp_Nora En Pure', 3, 'electronic')")
    db.commit()
    mb = FakeMb(labels={"[PIAS] Électronique": "mb1"},
                releases={"mb1": [{"title": "Some Single", "date": "2026-11-01", "artist": "Artist L"},
                                  {"title": "Ancient", "date": "2020-01-01", "artist": "Artist L"}]})
    catalog.search_results['artist:"Artist L" track:"Some Single"'] = [
        {**catalog.tracks["al_new"][0], "album": catalog.albums["al_new"]}]
    return SourceContext(conn=db, sp=catalog, dz=deezer, mb=mb, raw=None, settings=settings(), today=TODAY)


def names(cands):
    return [c.track["artists"][0]["name"] for c in cands]


def test_months_ago():
    assert months_ago(TODAY, 24) == date(2024, 12, 20) and months_ago(date(2026, 3, 31), 1) == date(2026, 2, 28)


def test_similar_skips_profile_artists(ctx):
    got = names(from_similar(ctx, "electronic", seeds=[seed("Tinlicker")]))
    assert "YOTTO" in got and "Nora En Pure" not in got


def test_similar_reason_and_value(ctx):
    c = next(from_similar(ctx, "electronic", [seed("Tinlicker")]))
    assert (c.source_type, c.source_value, c.reason) == ("similar", "Tinlicker", "podobny do Tinlicker")


def test_release_window_and_max_three(ctx, catalog):
    cands = list(from_similar(ctx, "electronic", [seed("Tinlicker")]))
    assert catalog.since_seen == {date(2024, 12, 20)}
    assert all(c.track["album"]["release_date"] >= "2024-12-20" for c in cands)
    assert {c.track["album"]["name"] for c in cands} == {"Night", "Mid"}


def test_one_version_per_release(ctx):
    nights = [c.track["name"] for c in from_similar(ctx, "electronic", [seed("Tinlicker")])
              if c.track["album"]["name"] == "Night"]
    assert nights == ["Night (Extended Mix)"]


def test_similar_polish_skips_rap(ctx):
    got = names(from_similar(ctx, "polish", [seed("Fukaj")]))
    assert got == ["Daria"]


def test_label_reason(ctx):
    c = next(from_labels(ctx, [seed_track("Reborn", "Tinlicker", isrc="GBENL2504614")]))
    assert c.source_type == "label" and c.reason == "wytwórnia [PIAS] Électronique, jak Tinlicker"
    assert c.source_value == "[PIAS] Électronique"


def test_label_releases_window_12_months(ctx):
    titles = {c.track["album"]["name"] for c in from_labels(ctx, [seed_track("Reborn", "Tinlicker", "GBENL2504614")])}
    assert titles == {"Some Single"}


def test_label_global_failure_propagates(ctx):
    ctx.mb.fail = ApiError(503, "https://musicbrainz.org")
    with pytest.raises(ApiError):
        list(from_labels(ctx, [seed_track("Reborn", "Tinlicker", isrc="GBENL2504614")]))


def test_remixer_from_title(ctx):
    c = next(from_remixers(ctx, "electronic", [seed_track("girl$ - Layton Giordani Remix", "Dom Dolla")]))
    assert c.source_value == "Layton Giordani" and c.reason == "remix/współpraca: Layton Giordani (z „girl$ - Layton Giordani Remix”)"


def test_remixer_collaborator_outside_profile(ctx):
    got = [c.source_value for c in from_remixers(ctx, "electronic",
                                                 [seed_track("Duo", "Tinlicker", extra=("Marsh", "Nora En Pure"))])]
    assert got == ["Marsh"]


def test_two_hop(ctx):
    c = next(from_two_hop(ctx, "electronic", ["Tinlicker"]))
    assert c.track["artists"][0]["name"] == "Marsh" and c.reason == "dwa kroki od Tinlicker (przez YOTTO)"
    assert c.source_value == "YOTTO"


def test_fav_new_reason_and_window(ctx, catalog):
    cands = list(from_favorites_new(ctx, "electronic", [seed("Tinlicker")]))
    assert [c.reason for c in cands] == ["nowe od Tinlicker"] and catalog.since_seen == {date(2026, 6, 20)}


def test_per_seed_error_is_skipped(ctx, deezer):
    def boom(artist_id, limit=10):
        raise ApiError(500, "x")
    deezer.related_artists = boom
    assert list(from_similar(ctx, "electronic", [seed("Tinlicker")])) == []


def test_release_tracks_via_deezer(ctx, catalog, deezer):
    ctx.settings = settings(ALBUM_TRACKS_VIA_DEEZER="true")
    deezer.search_results["Tinlicker|Reborn"] = [{"id": 8, "artist": {"name": "Ktoś inny"}, "album": {"id": 400}},
                                                  {"id": 9, "artist": {"name": "Tinlicker"}, "album": {"id": 500}}]
    deezer.albums[500] = {"tracks": [{"title": "Reborn (Extended Mix)", "duration": 360, "artist": {"name": "Tinlicker"}},
                                     {"title": "Reborn - Edit", "duration": 200, "artist": {"name": "Tinlicker"}}]}
    catalog.search_results['artist:"Tinlicker" track:"Reborn"'] = [
        sp_track("rx", "Reborn - Extended Mix", "Tinlicker", "sp_Tinlicker", duration_ms=360_000),
        sp_track("re", "Reborn - Edit", "Tinlicker", "sp_Tinlicker", duration_ms=200_000)]
    got = release_tracks(ctx, catalog.albums["t_new"])
    assert [t["id"] for t in got] == ["rx"] and got[0]["album"]["name"] == "Reborn"
