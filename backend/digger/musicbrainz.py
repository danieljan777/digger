"""MusicBrainz: wytwórnie i ich świeże wydania (≤ 1 zapytanie / 1.1 s, wymagany User-Agent)."""
from __future__ import annotations

from datetime import date

from digger.http import ApiClient
from digger.normalize import fold


class MusicBrainzApi:
    def __init__(self, client: ApiClient):
        self.c = client

    def find_label(self, name: str) -> str | None:
        target = fold(name)
        data = self.c.get_json("/label", {"query": f'label:"{name}"', "fmt": "json", "limit": 5})
        for lbl in data.get("labels", []):
            if int(lbl.get("score", 0)) == 100 and fold(lbl.get("name", "")) == target:
                return lbl["id"]
        return None

    def label_releases(self, label_mbid: str, since: date) -> list[dict]:
        # Przeglądanie release?label= zwraca najstarsze najpierw, więc używamy wyszukiwania z zakresem dat.
        query = f"laid:{label_mbid} AND date:[{since.isoformat()} TO 2099-12-31]"
        data = self.c.get_json("/release", {"query": query, "fmt": "json", "limit": 100})
        out = []
        since_s = since.isoformat()
        for r in data.get("releases", []):
            d = r.get("date") or ""
            credit = r.get("artist-credit") or [{}]
            if d >= since_s:
                out.append({"title": r.get("title", ""), "date": d, "artist": credit[0].get("name", "")})
        return out
