import pytest

from digger.matching import match_to_spotify
from fakes import sp_track


class SearchSp:
    def __init__(self):
        self.queries: list[str] = []
        self.results = {
            "isrc:GB1": [sp_track("by_isrc", "T", "A")],
            'artist:"Tinlicker" track:"Reborn"': [sp_track("reborn", "Reborn", "Tinlicker", duration_ms=200_000)],
            'artist:"Somebody Else" track:"Reborn"': [sp_track("reborn", "Reborn", "Tinlicker", duration_ms=200_000)],
            'artist:"Shouse" track:"Won\'t Forget You"': [
                sp_track("e", "Won't Forget You - Edit", "Shouse"),
                sp_track("x", "Won't Forget You - Extended Mix", "Shouse"),
                sp_track("r", "Won't Forget You - Radio Edit", "Shouse")],
            'artist:"Kölsch" track:"Grey"': [sp_track("k", "Grey", "Kölsch")],
        }

    def search_tracks(self, q):
        self.queries.append(q)
        return self.results.get(q, [])


@pytest.fixture
def fake_sp():
    return SearchSp()


def test_isrc_path(fake_sp):
    assert match_to_spotify(fake_sp, artist="A", title="T", isrc="GB1")["id"] == "by_isrc"


def test_isrc_miss_falls_back_to_text(fake_sp):
    assert match_to_spotify(fake_sp, artist="Tinlicker", title="Reborn", isrc="NOPE")["id"] == "reborn"


def test_duration_tolerance(fake_sp):
    assert match_to_spotify(fake_sp, artist="Tinlicker", title="Reborn", duration_ms=200_000 + 2_900)["id"] == "reborn"
    assert match_to_spotify(fake_sp, artist="Tinlicker", title="Reborn", duration_ms=200_000 + 3_100) is None


def test_artist_must_match(fake_sp):
    assert match_to_spotify(fake_sp, artist="Somebody Else", title="Reborn") is None


def test_prefers_extended(fake_sp):
    assert match_to_spotify(fake_sp, artist="Shouse", title="Won't Forget You")["name"].endswith("Extended Mix")


def test_title_version_stripped_and_diacritics_folded(fake_sp):
    assert match_to_spotify(fake_sp, artist="Kolsch", title="Grey (Extended Mix)") is None  # zapytanie z nazwą jak podana
    assert match_to_spotify(fake_sp, artist="Kölsch", title="Grey - Extended Mix")["id"] == "k"
