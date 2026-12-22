# Digger na Windows — plan wdrożenia

> Wykonanie: natywnie, zadanie po zadaniu, TDD (test czerwony → zielony → cały zestaw → commit).

**Cel:** paczka `Digger-windows.zip`, w której druga osoba klika `Digger.exe` i loguje się na swoje konto Spotify.
**Spec:** `docs/specs/2026-12-22-digger-windows-design.md`
**Technologia:** istniejący FastAPI + React, PyInstaller (onedir), GitHub Actions `windows-latest`, Python 3.11.

## Ograniczenia globalne

- Port 8787 i Redirect URI `http://127.0.0.1:8787/callback` są stałe.
- `.env` i zmienne środowiskowe mają pierwszeństwo przed Client ID z bazy; Linux działa jak dotąd.
- Dane w `%LOCALAPPDATA%\Digger\`. W paczce nie ma `.env` ani bazy.
- Teksty UI po polsku.

## Na co uważać w przeglądzie

1. Okno nie ma paska adresu: każda ścieżka błędu logowania musi wrócić na stronę Diggera, a nie na surowy JSON.
2. Konto niedopisane w User Management → 403; komunikat ma mówić, co zrobić.
3. Wylogowanie w trakcie budowania porcji → 409, nic nie kasujemy.
4. Obca strona nie może wywołać wylogowania (żądanie bez `application/json` odrzucone).
5. Program bez konsoli: `sys.stdout` to `None`; log do pliku, bez kodów logowania w logu.

## Zadania

### 1. Client ID z bazy
Pliki: `config.py`, `app.py`, `spotify/auth.py`, `scripts/spike_endpoints.py`, `tests/test_setup.py`, `tests/test_config.py`.
- `load_settings` bez Client ID zwraca `spotify_client_id=""`.
- `AppState.set_client_id(value)`; przy starcie puste ID uzupełniane z `settings.key = 'spotify_client_id'`.
- `GET /api/auth/status` → `{connected, configured, client_id_locked, redirect_uri}`.
- `PUT /api/auth/client-id {client_id}` → 204; 422 gdy nie 32 znaki hex; 409 gdy ID pochodzi ze środowiska; zmiana ID kasuje tokeny.
- `/api/auth/login` bez ID i błędy `/callback` → przekierowanie na `/?login=…` (`setup`, `denied`, `failed`).
- `ApiError` 403 → 403 z instrukcją o User Management; inne → 502.

### 2. Wylogowanie
Pliki: `profile.py` (`wipe_profile(conn)`), `spotify/auth.py` (`TokenStore.clear()`), `app.py`, `tests/test_setup.py`.
- `POST /api/auth/logout {"confirm": true}` → 204; 409 w trakcie budowania; Client ID i `cache_http` zostają.
- `authorize_url` z `show_dialog=true`.

### 3. Ekrany
Pliki: `frontend/src/api.ts`, `App.tsx`, `screens/Setup.tsx`, `index.css`. Sprawdzenie w przeglądarce.

### 4. Program startowy
Pliki: `backend/digger/desktop.py`, `tests/test_desktop.py`, `GET /api/ping` → `{"app": "digger"}`.
- `data_dir(env)`, `find_browser(env, exists)`, `probe(url)` → `digger|free|busy`, `browser_args(...)`, `self_test(...)`, `main(argv)`.
- Okno zamknięte → koniec. Proces przeglądarki, który oddał okno innej instancji (< 10 s), → czekamy, aż strona przestanie pingować (90 s).

### 5. Paczka
Pliki: `packaging/digger.spec`, `packaging/launcher.py`, `.github/workflows/windows.yml`.
- pytest, vitest, build, PyInstaller, `Digger.exe --self-test` (MP3 126 BPM ±1, strona główna z serwera), artefakt.

### 6. Instrukcja i przegląd
`packaging/CZYTAJ.txt` dla odbiorcy, sekcja w README, przegląd całej gałęzi.
