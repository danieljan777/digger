import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from digger.deezer import DeezerApi
from digger.http import ApiClient
from digger.musicbrainz import MusicBrainzApi
from digger.spotify.api import SpotifyApi

FIX = Path(__file__).parent / "fixtures"


def fx(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


@pytest.fixture
def dz(db, respx_mock):
    respx_mock.get("https://api.deezer.com/artist/4105090/related").mock(
        return_value=httpx.Response(200, json=fx("dz_related_tinlicker.json")))
    respx_mock.get("https://api.deezer.com/search/artist").mock(
        return_value=httpx.Response(200, json=fx("dz_search_artist_kolsch.json")))
    respx_mock.get("https://api.deezer.com/track/isrc:XX0000000000").mock(
        return_value=httpx.Response(200, json=fx("dz_isrc_error.json")))
    respx_mock.get("https://api.deezer.com/track/isrc:GBENL2504614").mock(
        return_value=httpx.Response(200, json=fx("dz_track_reborn.json")))
    respx_mock.get("https://api.deezer.com/album/864556402").mock(
        return_value=httpx.Response(200, json=fx("dz_album_reborn.json")))
    return DeezerApi(ApiClient(db, base_url="https://api.deezer.com", sleep=lambda s: None))


@pytest.fixture
def mb(db, respx_mock):
    respx_mock.get("https://musicbrainz.org/ws/2/label").mock(
        return_value=httpx.Response(200, json=fx("mb_label_search.json")))
    respx_mock.get("https://musicbrainz.org/ws/2/release").mock(
        return_value=httpx.Response(200, json=fx("mb_label_releases.json")))
    client = ApiClient(db, base_url="https://musicbrainz.org/ws/2",
                       user_agent="Digger/0.1 ( https://example.org )", sleep=lambda s: None)
    return MusicBrainzApi(client)


@pytest.fixture
def sp(db, respx_mock):
    respx_mock.get("https://api.spotify.com/v1/artists/a1/albums").mock(
        return_value=httpx.Response(200, json=fx("sp_artist_albums.json")))
    respx_mock.get("https://api.spotify.com/v1/search").mock(
        return_value=httpx.Response(200, json=fx("sp_search_tracks.json")))
    return SpotifyApi(ApiClient(db, base_url="https://api.spotify.com/v1", auth=lambda: "T", sleep=lambda s: None))


def test_deezer_related_names(dz):
    assert [a["name"] for a in dz.related_artists(4105090)][:2] == ["YOTTO", "Nora En Pure"]


def test_deezer_isrc_error_is_none(dz):
    assert dz.track_by_isrc("XX0000000000") is None


def test_deezer_isrc_found(dz):
    assert dz.track_by_isrc("GBENL2504614")["album"]["id"] == 864556402


def test_deezer_album_label(dz):
    assert dz.album(864556402)["label"] == "[PIAS] Électronique"


def test_search_artist_requires_exact_fold(dz):
    assert dz.search_artist("Kolsch")["name"] == "Kölsch"
    assert dz.search_artist("Nobody Here") is None


def test_mb_find_label(mb):
    assert mb.find_label("Anjunadeep") == "5b66608b-878d-4d7a-a96b-6da38356f6c8"
    assert mb.find_label("Anjunadeep Explorations X") is None


def test_mb_label_releases_filtered_by_date(mb, respx_mock):
    rel = mb.label_releases("5b66608b-878d-4d7a-a96b-6da38356f6c8", since=date(2026, 6, 1))
    assert rel and all(r["date"] >= "2026-06-01" for r in rel)
    assert set(rel[0]) == {"title", "date", "artist"}
    assert "laid:5b66608b" in respx_mock.calls.last.request.url.params["query"]


def test_mb_sends_user_agent(mb, respx_mock):
    mb.find_label("Anjunadeep")
    assert respx_mock.calls.last.request.headers["User-Agent"].startswith("Digger/0.1 (")


def test_spotify_search_limit_is_10(sp, respx_mock):
    assert sp.search_tracks("x")[0]["id"] == "t1"
    assert respx_mock.calls.last.request.url.params["limit"] == "10"


def test_spotify_artist_albums_since(sp):
    albums = sp.artist_albums("a1", date(2025, 1, 1))
    assert [a["id"] for a in albums] == ["alb_new", "alb_mid"]


def test_spotify_play_puts_position(sp, respx_mock):
    route = respx_mock.put("https://api.spotify.com/v1/me/player/play").mock(return_value=httpx.Response(204))
    sp.play("dev1", "spotify:track:t1", 140_000)
    req = route.calls.last.request
    assert req.url.params["device_id"] == "dev1"
    assert json.loads(req.content) == {"uris": ["spotify:track:t1"], "position_ms": 140_000}


def test_spotify_create_and_add(sp, respx_mock):
    respx_mock.post("https://api.spotify.com/v1/me/playlists").mock(
        return_value=httpx.Response(201, json={"id": "pl1"}))
    add = respx_mock.post("https://api.spotify.com/v1/playlists/pl1/items").mock(
        return_value=httpx.Response(201, json={"snapshot_id": "s"}))
    assert sp.create_playlist("Digger · Polskie", "Wykopaliska z Diggera") == "pl1"
    sp.add_to_playlist("pl1", ["spotify:track:t1"])
    assert json.loads(add.calls.last.request.content) == {"uris": ["spotify:track:t1"]}


def test_spotify_search_artist_exact_fold(db, respx_mock):
    respx_mock.get("https://api.spotify.com/v1/search").mock(return_value=httpx.Response(200, json={"artists": {"items": [
        {"id": "x", "name": "Kolsch Tribute", "genres": []}, {"id": "k", "name": "Kölsch", "genres": ["minimal techno"]}]}}))
    sp = SpotifyApi(ApiClient(db, base_url="https://api.spotify.com/v1", auth=lambda: "T", sleep=lambda s: None))
    assert sp.search_artist("Kolsch")["id"] == "k" and sp.search_artist("Nobody") is None
    assert respx_mock.calls.last.request.url.params["type"] == "artist"
    assert respx_mock.calls.last.request.url.params["limit"] == "10"
