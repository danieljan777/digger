import pytest

from digger.config import load_settings


def test_load_settings_requires_client_id():
    with pytest.raises(ValueError, match="SPOTIFY_CLIENT_ID"):
        load_settings({"MB_CONTACT": "https://x"})


def test_load_settings_defaults():
    s = load_settings({"SPOTIFY_CLIENT_ID": "abc", "MB_CONTACT": "https://x"})
    assert s.redirect_uri == "http://127.0.0.1:8787/callback" and s.host == "127.0.0.1"
    assert s.port == 8787 and s.frontend_url == "/"
    assert s.album_tracks_via_deezer is False and s.lastfm_api_key is None


def test_load_settings_flags():
    s = load_settings({"SPOTIFY_CLIENT_ID": "abc", "MB_CONTACT": "https://x",
                       "ALBUM_TRACKS_VIA_DEEZER": "true", "FRONTEND_URL": "http://127.0.0.1:5173/"})
    assert s.album_tracks_via_deezer is True and s.frontend_url == "http://127.0.0.1:5173/"
