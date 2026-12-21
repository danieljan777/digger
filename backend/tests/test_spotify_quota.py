"""Tryb deweloperski Spotify: /artists, /albums/{id}/tracks, /tracks zwracają 429 QUOTA_EXCEEDED z Retry-After ~24 h."""
import httpx
import pytest

from digger.http import ApiError
from digger.profile import import_profile
from digger.sources import release_tracks
from fakes import FakeSpotify, sp_track
from test_sources import catalog, ctx, deezer  # noqa: F401

QUOTA = {"error": {"status": 429, "message": "Too many requests", "reason": "QUOTA_EXCEEDED"}}


def test_quota_block_is_remembered_per_route(client_factory, respx_mock):
    a = respx_mock.get("https://q.test/albums/4aawyAB9vmqN3uQ7FjRGTy/tracks").mock(
        return_value=httpx.Response(429, headers={"Retry-After": "86294"}, json=QUOTA))
    b = respx_mock.get("https://q.test/albums/5bbwyAB9vmqN3uQ7FjRGTy/tracks").mock(
        return_value=httpx.Response(200, json={}))
    ok = respx_mock.get("https://q.test/search").mock(return_value=httpx.Response(200, json={"ok": 1}))
    c, sleeps = client_factory(base_url="https://q.test")
    with pytest.raises(ApiError):
        c.get_json("/albums/4aawyAB9vmqN3uQ7FjRGTy/tracks")
    with pytest.raises(ApiError) as e:  # inny album, ta sama trasa — bez zapytania do sieci
        c.get_json("/albums/5bbwyAB9vmqN3uQ7FjRGTy/tracks")
    assert e.value.status == 429 and a.call_count == 1 and b.call_count == 0 and sleeps == []
    assert c.get_json("/search", {"q": "x"}) == {"ok": 1} and ok.call_count == 1  # inne trasy działają


class QuotaSpotify(FakeSpotify):
    def artists(self, ids):
        raise ApiError(429, "https://api.spotify.com/v1/artists", "QUOTA_EXCEEDED")


def test_import_works_without_spotify_genres(db):
    res = import_profile(db, QuotaSpotify(), seed_playlist_id=None)
    assert res["artists"] > 0
    assert db.execute("select genres from artist where name='Tinlicker'").fetchone()[0] == "[]"


def test_release_tracks_falls_back_to_deezer_on_quota(ctx, catalog, deezer, monkeypatch):  # noqa: F811
    def blocked(album_id):
        raise ApiError(429, f"https://api.spotify.com/v1/albums/{album_id}/tracks", "QUOTA_EXCEEDED")
    monkeypatch.setattr(catalog, "album_tracks", blocked)
    deezer.search_results["Tinlicker|Reborn"] = [{"id": 9, "artist": {"name": "Tinlicker"}, "album": {"id": 500}}]
    deezer.albums[500] = {"tracks": [{"title": "Reborn (Extended Mix)", "duration": 360, "artist": {"name": "Tinlicker"}}]}
    catalog.search_results['artist:"Tinlicker" track:"Reborn"'] = [
        sp_track("rx", "Reborn - Extended Mix", "Tinlicker", "sp_Tinlicker", duration_ms=360_000)]
    got = release_tracks(ctx, catalog.albums["t_new"])
    assert [t["id"] for t in got] == ["rx"]


# --- tryb deweloperski: limit stron katalogu Spotify to max 10 ("Invalid limit" przy 50) -------

from datetime import date  # noqa: E402

from digger.spotify.api import SpotifyApi  # noqa: E402


def _album_page(ids_dates, nxt):
    return {"items": [{"id": i, "release_date": d} for i, d in ids_dates], "next": nxt}


def test_artist_albums_use_limit_10_and_stop_after_window(client_factory, respx_mock):
    seen = []

    def handler(request):
        limit = int(request.url.params["limit"])
        seen.append(limit)
        if limit > 10:
            return httpx.Response(400, json={"error": {"status": 400, "message": "Invalid limit"}})
        off = int(request.url.params["offset"])
        if off == 0:
            return httpx.Response(200, json=_album_page([("n1", "2026-11-01"), ("n2", "2026-09-01")], "more"))
        if off == 2:
            return httpx.Response(200, json=_album_page([("o1", "2020-01-01"), ("o2", "2019-01-01")], "more"))
        raise AssertionError("pobrano stronę spoza okna dat")

    respx_mock.get("https://sp.test/artists/A/albums").mock(side_effect=handler)
    c, _ = client_factory(base_url="https://sp.test")
    got = SpotifyApi(c).artist_albums("A", date(2026, 1, 1))
    assert [a["id"] for a in got] == ["n1", "n2"] and set(seen) == {10}
