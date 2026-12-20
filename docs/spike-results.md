# Wyniki sprawdzenia endpointów Spotify

| endpoint | status | uwaga |
|---|---|---|
| GET /me | 200 | product=None |
| GET /me/playlists | 200 | total=55 |
| GET /me/top/artists | 200 | items=1 |
| GET /search (track) | 200 | isrc=tak |
| GET /search (artist) | 200 | items=1 |
| GET /artists/{id} | 429 | niedostępny |
| GET /artists?ids= | 429 | niedostępny |
| GET /artists/{id}/albums | 200 | items=5 |
| GET /albums/{id}/tracks | 429 | niedostępny |
| GET /tracks?ids= | 429 | niedostępny |

Zalecenie: ALBUM_TRACKS_VIA_DEEZER=true

## Wnioski (2026-12-20, świeża aplikacja w trybie deweloperskim)

- `GET /artists/{id}`, `GET /artists?ids=`, `GET /albums/{id}/tracks`, `GET /tracks?ids=` → `429` z
  `reason: QUOTA_EXCEEDED` i `Retry-After` ≈ 86 300 s (~24 h), jeszcze przed jakimkolwiek importem. Traktujemy je
  jako niedostępne.
- Działają: `/me`, `/me/playlists`, `/me/top/*`, `/search` (track z ISRC, artist), `/artists/{id}/albums`.
- `GET /me` nie zwraca `product` (brak zakresu `user-read-private`) — bez znaczenia dla Diggera.
- Skutki w kodzie:
  - `ApiClient` zapamiętuje blokadę dziennego limitu per trasa i nie odpytuje jej ponownie (`429` od razu).
  - `release_tracks` przy `429` sam przechodzi na listę utworów z Deezera + dopasowanie wyszukiwaniem Spotify —
    `ALBUM_TRACKS_VIA_DEEZER=true` nie jest konieczne, ale oszczędza jedno zapytanie na album.
  - Import gustu działa bez gatunków ze Spotify; nurty przypisuje według gatunków z Deezera.
