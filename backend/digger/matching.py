"""Dopasowanie utworu z zewnętrznego źródła (Deezer/MusicBrainz) do katalogu Spotify."""
from __future__ import annotations

from digger.normalize import fold, strip_version, version_rank

DURATION_TOLERANCE_MS = 3000


def match_to_spotify(sp, *, artist: str, title: str, duration_ms: int | None = None,
                     isrc: str | None = None) -> dict | None:
    if isrc:
        hits = sp.search_tracks(f"isrc:{isrc}")
        if hits:
            return hits[0]
    target = fold(artist)
    candidates = []
    for t in sp.search_tracks(f'artist:"{artist}" track:"{strip_version(title)}"'):
        if not any(fold(a.get("name", "")) == target for a in t.get("artists", [])):
            continue
        if duration_ms is not None and abs((t.get("duration_ms") or 0) - duration_ms) > DURATION_TOLERANCE_MS:
            continue
        candidates.append(t)
    if not candidates:
        return None
    return min(candidates, key=lambda t: version_rank(t.get("name", "")))
