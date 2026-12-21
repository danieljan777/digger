"""Filtry kandydatów, wagi źródeł (uczenie z decyzji) i skład porcji."""
from __future__ import annotations

from datetime import date
from typing import Callable, Iterable

from digger.normalize import norm_key, version_rank
from digger.sources import Candidate
from digger.spotify.api import pad_date

MIN_ELECTRONIC_MS = 120_000
MAX_PER_ARTIST = 2
MAX_UNKNOWN_BPM = 3
FAV_SHARE = 0.2
TOP_SHARE, MID_SHARE = 0.6, 0.25
REPEAT_DAMPING = 0.7
DEFAULT_WEIGHT = 0.5  # = source_weight(0, 0)

Key = tuple[str, str]


def source_weight(hits: int, tries: int) -> float:
    return (hits + 1) / (tries + 2)


def freshness(release_date: str, today: date) -> float:
    try:
        age = (today - date.fromisoformat(pad_date(release_date))).days
    except ValueError:
        return 0.6
    if age <= 90:
        return 1.0
    if age <= 365:
        return 0.8
    return 0.6


def _key(c: Candidate) -> str:
    return norm_key([a.get("name", "") for a in c.track.get("artists", [])], c.track.get("name", ""))


def filter_candidates(cands: Iterable[Candidate], *, known_keys: set[str], judged_ids: set[str], stream: str,
                      bpm_range: tuple[float, float] | None,
                      bpm_of: Callable[[str], float | None]) -> list[Candidate]:
    best: dict[str, Candidate] = {}
    for c in cands:
        t = c.track
        k = _key(c)
        if k in known_keys or t["id"] in judged_ids:
            continue
        if stream == "electronic":
            if (t.get("duration_ms") or 0) < MIN_ELECTRONIC_MS:
                continue
            if bpm_range is not None:
                bpm = bpm_of(t["id"])
                if bpm is not None and not (bpm_range[0] - 1 <= bpm <= bpm_range[1] + 1):
                    continue
        if k not in best or version_rank(t.get("name", "")) < version_rank(best[k].track.get("name", "")):
            best[k] = c
    return list(best.values())


def _tiers(cands: list[Candidate], weights: dict[Key, float]) -> tuple[list, list, list, list]:
    """Podział na koszyki: fav_new, górny tercyl, średni tercyl, eksploracja (dolny tercyl + nowe źródła)."""
    fav = [c for c in cands if c.source_type == "fav_new"]
    explore_types = {"two_hop"}
    regular_keys = sorted(
        {(c.source_type, c.source_value) for c in cands
         if c.source_type != "fav_new" and c.source_type not in explore_types
         and not (c.source_type == "label" and (c.source_type, c.source_value) not in weights)},
        key=lambda k: (-weights.get(k, DEFAULT_WEIGHT), k))
    n = len(regular_keys)
    third = max(1, round(n / 3)) if n else 0
    top_keys = set(regular_keys[:third])
    mid_keys = set(regular_keys[third:2 * third])
    top = [c for c in cands if (c.source_type, c.source_value) in top_keys]
    mid = [c for c in cands if (c.source_type, c.source_value) in mid_keys]
    explore = [c for c in cands if c.source_type != "fav_new"
               and (c.source_type, c.source_value) not in top_keys | mid_keys]
    return fav, top, mid, explore


def compose_batch(cands: list[Candidate], *, weights: dict[Key, float], size: int = 20, stream: str,
                  bpm_of: Callable[[str], float | None], today: date,
                  already: Iterable[Candidate] = ()) -> list[Candidate]:
    """Skład porcji. `weights` zawiera tylko źródła już próbowane (tries > 0); brak klucza = źródło nowe.

    `already` to pozycje wybrane wcześniej w tej samej porcji (faza A) — liczą się do limitów, ale nie do `size`.
    """
    cands = sorted(cands, key=lambda c: c.track["id"])
    already = list(already)
    chosen: list[Candidate] = []
    chosen_ids: set[str] = set()
    per_artist: dict[str, int] = {}
    per_value: dict[str, int] = {}
    unknown_bpm = 0

    def allowed(c: Candidate) -> bool:
        if c.track["id"] in chosen_ids:
            return False
        if per_artist.get(c.track["artists"][0]["id"], 0) >= MAX_PER_ARTIST:
            return False
        if stream == "electronic" and bpm_of(c.track["id"]) is None and unknown_bpm >= MAX_UNKNOWN_BPM:
            return False
        return True

    def score(c: Candidate) -> float:
        w = weights.get((c.source_type, c.source_value), DEFAULT_WEIGHT)
        return (w * freshness(c.track["album"].get("release_date", ""), today)
                * REPEAT_DAMPING ** per_value.get(c.source_value, 0))

    def take(pool: list[Candidate], quota: int) -> None:
        for _ in range(quota):
            if len(chosen) >= size:
                return
            options = [c for c in pool if allowed(c)]
            if not options:
                return
            best = min(options, key=lambda c: (-score(c), c.track["id"]))
            chosen.append(best)
            count(best)

    def count(c: Candidate) -> None:
        nonlocal unknown_bpm
        chosen_ids.add(c.track["id"])
        aid = c.track["artists"][0]["id"]
        per_artist[aid] = per_artist.get(aid, 0) + 1
        per_value[c.source_value] = per_value.get(c.source_value, 0) + 1
        if stream == "electronic" and bpm_of(c.track["id"]) is None:
            unknown_bpm += 1

    for c in already:
        count(c)
    fav, top, mid, explore = _tiers(cands, weights)
    fav_before = sum(1 for c in already if c.source_type == "fav_new")
    take(fav, max(0, round(FAV_SHARE * (size + len(already))) - fav_before))
    rest = size - len(chosen)
    q_top, q_mid = round(TOP_SHARE * rest), round(MID_SHARE * rest)
    take(top, q_top)
    take(mid, q_mid)
    take(explore, rest - q_top - q_mid)
    take([c for c in cands if c.source_type != "fav_new"], size - len(chosen))  # uzupełnienie niedoborów
    return chosen
