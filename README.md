# Digger

Lokalna aplikacja, która wykopuje świeże numery z okolic tego, czego słuchasz w Spotify, i daje je posłuchać od razu
od środka utworu. Dwa nurty: **Elektronika** (melodic house / progressive / trance, z filtrem tempa) i **Polskie**
(bez rapu). Co weźmiesz, trafia na playlisty „Digger · Elektronika” i „Digger · Polskie”.

Skąd biorą się propozycje: podobni artyści (Deezer), nowe wydania z wytwórni Twoich ulubionych numerów (MusicBrainz),
remixerzy i współpracownicy, „dwa kroki” od artystów, którzy już trafiali, oraz ok. 20% nowości od ulubionych. Tempo
liczone jest lokalnie z 30-sekundowych podglądów Deezera. Digger uczy się, które źródła trafiają: im częściej coś
bierzesz, tym częściej je pyta.

*A local app that digs up fresh tracks around your Spotify taste and lets you audition them instantly. Polish UI.*

## Wymagania

- Konto Spotify **Premium** (odtwarzanie w przeglądarce działa tylko z Premium)
- Python 3.11 lub nowszy, Node.js 24
- `git`; polecenia poniżej są dla Linuksa
- Przeglądarka z obsługą DRM (Chrome, Firefox, Edge). Bez niej Digger zagra na innym urządzeniu ze Spotify.

## Windows

Paczka `Digger-windows.zip` działa bez Pythona i Node.js: rozpakuj ją i uruchom `Digger\Digger.exe`.
Program otwiera okno w Chrome (zapas: Edge), a przy pierwszym uruchomieniu pyta o Client ID. Dane trzyma w
`%LOCALAPPDATA%\Digger`. Instrukcja dla odbiorcy jest w paczce (`CZYTAJ.txt`).

Paczkę buduje GitHub Actions. Aby zbudować własną, zrób fork repozytorium, a potem wybierz w nim
Actions → „Paczka Windows” → Run workflow. Gotowy plik pobierzesz ze strony tego uruchomienia.

W paczce nie ma `.env`, bazy ani Client ID. Aplikacja Spotify w trybie deweloperskim wpuszcza najwyżej 5 osób:
jeśli ktoś ma użyć Twojego Client ID, dopisz jego e-mail w User Management.

## Aplikacja w Spotify for Developers

1. Wejdź na https://developer.spotify.com/dashboard i utwórz aplikację, np. „Digger”.
2. Zaznacz **Web API** i **Web Playback SDK**.
3. Redirect URI: `http://127.0.0.1:8787/callback` (dokładnie tak, z `127.0.0.1`, nie `localhost`).
4. Skopiuj **Client ID**. Client Secret nie jest potrzebny — logowanie używa PKCE.

## Konfiguracja `.env`

```bash
cp .env.example .env
```

Zamiast `.env` można wpisać Client ID na ekranie startowym (zapisze się w bazie). Uzupełnij w `.env`:

| Zmienna | Co wpisać |
|---|---|
| `SPOTIFY_CLIENT_ID` | Client ID z punktu wyżej |
| `MB_CONTACT` | Adres kontaktowy dla MusicBrainz (wymagają go w nagłówku User-Agent), np. link do Twojego repozytorium |
| `FRONTEND_URL` | `http://127.0.0.1:5173/` w trybie dev; `scripts/run.sh` sam ustawia `/` |
| `ALBUM_TRACKS_VIA_DEEZER` | `true`, jeśli `scripts/spike_endpoints.py` pokaże, że Spotify blokuje listy utworów albumu |

Plik `.env` jest w `.gitignore` i nie trafia do repozytorium.

## Instalacja

```bash
git clone https://github.com/danieljan777/digger.git
cd digger
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
npm --prefix frontend ci
```

## Uruchomienie

```bash
bash scripts/run.sh
```

Otwórz http://127.0.0.1:8787, kliknij „Połącz ze Spotify”, zaimportuj gust i sprawdź nurty. Potem „Odsłuch” → „Nowa porcja”.

Baza danych leży w `data/digger.db` (zmienisz to zmienną `DIGGER_DB`).

### Tryb deweloperski

W dwóch terminalach:

```bash
.venv/bin/uvicorn digger.app:main --factory --host 127.0.0.1 --port 8787 --reload
```

```bash
npm --prefix frontend run dev
```

Frontend: http://127.0.0.1:5173 (Vite przekazuje `/api` i `/callback` do backendu).

### Testy

```bash
.venv/bin/pytest -q
```

```bash
npm --prefix frontend test
```

### Sprawdzenie endpointów Spotify

Spotify ogranicza API aplikacjom w trybie deweloperskim. Po pierwszym zalogowaniu:

```bash
.venv/bin/python scripts/spike_endpoints.py > docs/spike-results.md
```

Skrypt wypisze, które endpointy działają, i zaleci wartość `ALBUM_TRACKS_VIA_DEEZER`.

## Skróty klawiszowe (odsłuch)

| Klawisz | Działanie |
|---|---|
| `↑` lub `W` | Bierz — dodaj do playlisty nurtu i przejdź dalej |
| `→` lub `D` | Dalej — pomiń |
| Spacja | Pauza / graj |
| `←` | Cofnij 20 s |
| `S` | Naprzód 20 s |

Każdy utwór startuje od ustawionego procentu długości (domyślnie 35%), ale tak, żeby zostało co najmniej 30 s do końca.

## Playlista-nasiono z podsumowania roku

Spotify nie udostępnia aplikacjom zawartości swoich playlist (np. „Twoje ulubione utwory w 2026 roku”). Zrób kopię:
otwórz tę playlistę w aplikacji Spotify na komputerze, zaznacz wszystkie utwory (`Ctrl+A`), kliknij prawym
przyciskiem → **Dodaj do playlisty** → **Nowa playlista**. Przy imporcie gustu wybierz tę kopię jako
„Dodatkowa playlista-nasiono” — jej utwory liczą się najmocniej.

## Prywatność

Digger działa tylko na tym komputerze: serwer nasłuchuje wyłącznie na `127.0.0.1`, tokeny Spotify są w lokalnej bazie
SQLite. Do Deezera i MusicBrainz idą tylko nazwy artystów, tytuły i kody ISRC.

## Zastrzeżenie

Projekt do użytku prywatnego i niekomercyjnego. Każdy użytkownik odpowiada za przestrzeganie regulaminów Spotify,
Deezera i MusicBrainz. Projekt nie jest powiązany z żadną z tych usług.

## Licencja

[MIT](LICENSE)
