from collections import Counter
from datetime import date

import pytest

from digger.normalize import norm_key
from digger.ranking import compose_batch, filter_candidates, freshness, source_weight
from fakes import cand

TODAY = date(2026, 12, 20)


@pytest.fixture
def many_cands():
    cs = [cand(f"Art{a}", f"Song {a}-{i}", source_value=f"Seed{a % 5}") for a in range(15) for i in range(4)]
    cs += [cand(f"Fav{a}", f"New {a}-{i}", source_type="fav_new", source_value=f"Fav{a}") for a in range(5) for i in range(2)]
    return cs


@pytest.fixture
def cands_two_sources():
    return ([cand(f"A{i}", f"a{i}", source_value="A") for i in range(10)]
            + [cand(f"B{i}", f"b{i}", source_value="B") for i in range(10)])


def test_source_weight():
    assert source_weight(0, 0) == 0.5 and source_weight(3, 4) == pytest.approx(4 / 6)


def test_freshness():
    assert freshness("2026-11-01", TODAY) == 1.0 and freshness("2026-03", TODAY) == 0.8
    assert freshness("2024", TODAY) == 0.6


def test_filters_known_versions():
    known = {norm_key(["Shouse"], "Won't Forget You - Edit")}
    out = filter_candidates([cand("Shouse", "Won't Forget You - Extended Mix")], known_keys=known, judged_ids=set(),
                            stream="electronic", bpm_range=(122, 135), bpm_of=lambda _: 126)
    assert out == []


def test_filters_judged_ids():
    out = filter_candidates([cand("A", "x", id="j")], known_keys=set(), judged_ids={"j"}, stream="polish",
                            bpm_range=None, bpm_of=lambda _: None)
    assert out == []


def test_filters_short_and_bpm():
    cs = [cand("A", "Short", duration_ms=110_000), cand("B", "Fast", id="fast"), cand("C", "NoBpm", id="nobpm"),
          cand("D", "Edge", id="edge")]
    bpm = {"fast": 140.0, "edge": 135.9}.get
    out = filter_candidates(cs, known_keys=set(), judged_ids=set(), stream="electronic", bpm_range=(122, 135), bpm_of=bpm)
    assert [c.track["id"] for c in out] == ["nobpm", "edge"]


def test_polish_keeps_short_tracks():
    out = filter_candidates([cand("A", "Short", duration_ms=110_000)], known_keys=set(), judged_ids=set(),
                            stream="polish", bpm_range=None, bpm_of=lambda _: None)
    assert len(out) == 1


def test_dedupes_versions_prefers_extended():
    cs = [cand("Shouse", "Call My Name - Radio Edit", id="r"), cand("Shouse", "Call My Name - Extended Mix", id="e")]
    out = filter_candidates(cs, known_keys=set(), judged_ids=set(), stream="polish", bpm_range=None, bpm_of=lambda _: None)
    assert [c.track["id"] for c in out] == ["e"]


def test_max_two_per_artist(many_cands):
    batch = compose_batch(many_cands, weights={}, size=20, stream="electronic", bpm_of=lambda _: 126, today=TODAY)
    assert max(Counter(c.track["artists"][0]["id"] for c in batch).values()) <= 2


def test_fav_new_share(many_cands):
    batch = compose_batch(many_cands, weights={}, size=20, stream="electronic", bpm_of=lambda _: 126, today=TODAY)
    assert len(batch) == 20 and sum(c.source_type == "fav_new" for c in batch) <= 4


def test_unknown_bpm_cap(many_cands):
    batch = compose_batch(many_cands, weights={}, size=20, stream="electronic", bpm_of=lambda _: None, today=TODAY)
    assert len(batch) <= 3


def test_polish_ignores_bpm_cap(many_cands):
    assert len(compose_batch(many_cands, weights={}, size=20, stream="polish", bpm_of=lambda _: None, today=TODAY)) == 20


def test_better_source_wins(cands_two_sources):
    batch = compose_batch(cands_two_sources, weights={("similar", "A"): 0.9, ("similar", "B"): 0.1},
                          size=5, stream="electronic", bpm_of=lambda _: 126, today=TODAY)
    assert sum(c.source_value == "A" for c in batch) > sum(c.source_value == "B" for c in batch)


def test_same_source_is_damped():
    cs = [cand(f"A{i}", f"a{i}", source_value="A") for i in range(6)] + [cand("Z", "z", source_value="Z")]
    batch = compose_batch(cs, weights={("similar", "A"): 0.6, ("similar", "Z"): 0.5}, size=3, stream="polish",
                          bpm_of=lambda _: None, today=TODAY)
    assert "Z" in {c.source_value for c in batch}


def test_deterministic(many_cands):
    kw = dict(weights={}, size=20, stream="electronic", bpm_of=lambda _: 126, today=TODAY)
    assert compose_batch(many_cands, **kw) == compose_batch(list(reversed(many_cands)), **kw)


def test_fav_new_cap_holds_on_shortage():
    cs = [cand(f"F{i}", f"f{i}", source_type="fav_new", source_value=f"F{i}") for i in range(10)]
    assert len(compose_batch(cs, weights={}, size=20, stream="polish", bpm_of=lambda _: None, today=TODAY)) == 4
