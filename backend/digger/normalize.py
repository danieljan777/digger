"""Normalizacja tytułów: wersje (Extended/Edit/...), klucze porównań, remixerzy."""
from __future__ import annotations

import re
import unicodedata

# Znaczniki wersji, które NIE zmieniają utworu (to ten sam utwór w innym cięciu).
_VERSION_WORDS = (
    r"extended mix|extended version|extended|original mix|radio edit|radio mix|club mix|edit mix|edit|"
    r"remastered(?: \d{4})?|\d{4} remaster(?:ed)?|remaster|'\d{2}"
)
_DASH_VERSION = re.compile(rf"\s+-\s+(?:{_VERSION_WORDS})\s*$", re.IGNORECASE)
_PAREN_VERSION = re.compile(rf"\s*[\(\[](?:{_VERSION_WORDS})[\)\]]\s*", re.IGNORECASE)
# „feat.” tylko jako osobne słowo: w nawiasie albo po spacji, do „ - ”, nawiasu lub końca tytułu
_FEAT = re.compile(
    r"\s*[\(\[]\s*(?:feat\.?|ft\.?|featuring)\s+[^\)\]]*[\)\]]"
    r"|\s+(?:feat\.?|ft\.?|featuring)\s+.*?(?=\s+-\s+|\s*[\(\[]|$)",
    re.IGNORECASE)
_REMIX = re.compile(r"(?:\s-\s|[\(\[])\s*(?P<name>[^\(\)\[\]]+?)\s+(?:remix|rework|remake)\s*[\)\]]?\s*$",
                    re.IGNORECASE)

_SPECIAL = str.maketrans({"ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "đ": "d", "ß": "ss", "$": "s"})


def fold(s: str) -> str:
    s = s.translate(_SPECIAL)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def strip_version(title: str) -> str:
    t = _FEAT.sub("", title)
    prev = None
    while prev != t:
        prev = t
        t = _DASH_VERSION.sub("", t)
        t = _PAREN_VERSION.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip(" -")


def norm_key(artist_names: list[str], title: str) -> str:
    first = artist_names[0] if artist_names else ""
    return f"{fold(first)}|{fold(strip_version(title))}"


def version_rank(title: str) -> int:
    t = title.lower()
    if "extended" in t:
        return 0
    if "original mix" in t:
        return 1
    if re.search(r"\bedit\b", t):
        return 3
    return 2


def parse_remixers(title: str) -> list[str]:
    m = _REMIX.search(title)
    return [m.group("name").strip()] if m else []
