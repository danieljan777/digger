# Digger — projekt aplikacji do odkrywania muzyki ze Spotify

Data: 2026-12-20 · Status: do akceptacji (po przeglądzie wykonawcy i odpowiedziach właściciela)

## 1. Po co to jest

Właściciel chce, żeby **szukanie nowej muzyki znów sprawiało przyjemność**. Algorytm Spotify w kółko podsuwa te same rzeczy. Digger ma regularnie podawać porcje **świeżych, nieznanych utworów**, które „bujają” w jego klimacie. Ocenia się je szybko, na zasadzie „bierz / dalej”. Trafione lądują na playliście w Spotify.

Gust właściciela (z playlisty „Twoje ulubione utwory w 2026 roku”, 46 utworów):

- **Elektronika:** melodic / progressive house, trance, melodic techno (Tinlicker, Cosmic Gate, Nora En Pure, Guy J, Kölsch, Yotto, ARTBAT, Ferry Corsten, Hernan Cattaneo, deadmau5, Eli & Fur, RÜFÜS DU SOL, Layton Giordani). Tempo prawie zawsze **122–135 BPM**.
- **Polskie numery:** Fukaj, Vito Bambino, Kuban, Kaśka Sochacka. To **osobny nurt** z własną porcją. Nie mieszamy go z elektroniką i nie filtrujemy po BPM.
  - **Bez rapu** (decyzja właściciela). Nurt obejmuje polski pop, alt-pop i piosenkę autorską.
  - Polscy producenci elektroniki trafiają do „Elektroniki”, bo liczy się brzmienie, nie narodowość.

Właściciel ma **Spotify Premium** na koncie, którego słucha.

Kluczowe spostrzeżenie: w tej elektronice nowości odkrywa się przez **wytwórnie, remixerów i ludzi grających podobnie**, a nie przez etykiety gatunków.

## 2. Cele, nie-cele, anty-cele

**Cele**
- Porcja (ok. 20 utworów) nieznanych utworów na żądanie, osobno dla każdego nurtu: „Elektronika” i „Polskie”.
- Szybki odsłuch: od razu słychać „mięso” utworu, a decyzja zajmuje jeden klawisz lub kliknięcie.
- Przy każdym utworze krótkie **„dlaczego”** (np. „wytwórnia Anjunadeep, jak Tinlicker”, „podobny do Yotto”).
- Wzięte utwory trafiają na playlistę w Spotify (jedna na nurt).
- Aplikacja uczy się na decyzjach: źródła, które dają trafienia, dostają większą wagę.
- Suwak BPM dla elektroniki (domyślnie 122–135).

**Nie-cele (na teraz)**
- Wdrożenie w chmurze i użycie na telefonie (to kolejny etap, „wariant B”).
- Wielu użytkowników.
- Import pełnej historii słuchania (Extended Streaming History). Możliwy później.
- Statystyki, wykresy, „Wrapped”.

**Anty-cele (porażka, nawet jeśli technicznie działa)**
- Podsuwanie utworów, które właściciel już zna (są w bibliotece, w topkach albo były już ocenione).
- Porcje zapchane hitami z topek i „HOUSE MIX 2026 🔥” albo tym samym artystą pięć razy.
- Odsłuch od pierwszych sekund (intro DJ-skie trwa często ponad minutę, a z intra nie da się ocenić utworu).
- Uciążliwość: długie ładowanie porcji, ciągłe ponowne logowanie.

## 3. Ograniczenia (sprawdzone 2026-12-20)

**Spotify Web API (tier „Personal”, dawniej Development Mode)**
- Właściciel aplikacji musi mieć **Premium**. Aplikacja jest do użytku prywatnego i niekomercyjnego.
- **Brak:** `audio-features`, `audio-analysis`, `recommendations`, `related-artists` (zablokowane dla nowych aplikacji od XI 2024), `GET /artists/{id}/top-tracks`, pola `popularity` i `followers`, pola `label` w albumie.
- **Jest:** `GET /me/top/{artists|tracks}` (3 zakresy czasu), `GET /me/tracks`, `GET /me/player/recently-played` (maks. 50 ostatnich), `GET /search` (**limit maks. 10 wyników na zapytanie**), `GET /artists/{id}/albums`, `POST /me/playlists`, `POST /playlists/{id}/items`. Hurtowe `GET /tracks` i `GET /artists` przywrócono w grudniu 2026.
- `Get Playlist Items` zwraca zawartość **tylko playlist użytkownika**. Cudzych playlist (np. oficjalnych playlist wytwórni) nie da się przeczytać.
- Pole `genres` u artysty nie jest w changelogach oznaczone jako usunięte. Możemy z niego korzystać, ale nic nie może od niego zależeć.
- `external_ids` (ISRC) usunięto w lutym i według changelogu przywrócono w marcu. **Do potwierdzenia przy budowie.** Jeśli ISRC nie ma, dopasowujemy utwory po artyście, tytule i długości.
- Redirect URI: `localhost` jest **niedozwolone**, trzeba użyć `http://127.0.0.1:<port>/callback`. Logowanie przez Authorization Code + PKCE.
- **Web Playback SDK** działa i wymaga Premium. Odtwarza w przeglądarce jako „urządzenie” Spotify i pozwala przewijać (`seek`).

**Deezer API (publiczne, bez klucza, sprawdzone na żywo)**
- `GET /search?q=...` (wyszukiwanie z cudzysłowami pól nie działa, używamy zwykłego tekstu), `GET /track/{id}`, `GET /track/isrc:{ISRC}`, `GET /album/{id}` (ma **`label`**, `genres`, `release_date`), `GET /artist/{id}/related` (**bardzo trafne**: dla Tinlickera YOTTO, Nora En Pure, Eli & Fur, Lane 8, Marsh, Ben Böhmer), `GET /artist/{id}/albums`.
- 30-sekundowe próbki MP3 (`preview`). Używamy ich **tylko do analizy tempa**, nie do odsłuchu.
- Pole `bpm` jest praktycznie zawsze 0, więc się do niego nie nadaje.
- Wyszukiwanie albumów po wytwórni (`label:"..."`) nie zwraca wyników. Katalog wytwórni bierzemy z MusicBrainz.

**MusicBrainz**
- Średnio 1 zapytanie na sekundę na IP. Obowiązkowy nagłówek `User-Agent` z nazwą aplikacji i kontaktem (np. `Digger/0.1 ( https://github.com/<repo> )`, bez prywatnego maila). Daje wydania wytwórni (`/ws/2/release?label=<mbid>`) oraz relacje remix/remixer i producent.

**Last.fm** (`artist.getSimilar`, `tag.getTopArtists`): opcjonalne źródło, nie udało się dziś zweryfikować dokumentacji. Wchodzi dopiero, jeśli działa i jest potrzebne.

**Środowisko właściciela:** Debian/Ubuntu x86_64, Node 24.22, npm 12, pnpm 12, Python 3 (pakiety tylko w `.venv`, nigdy globalnie przez `pip`).

## 4. Rozważane podejścia

| | Podejście | Zyski | Koszty |
|---|---|---|---|
| **A (wybrane)** | Lokalna aplikacja webowa na `127.0.0.1`, własna aplikacja Spotify (Personal), SQLite | Pełna kontrola, szybki odsłuch i „bierz/dalej”, uczenie się na decyzjach | Jednorazowa konfiguracja kluczy, działa tylko na tym komputerze |
| B | To samo, wdrożone w chmurze | Działa wszędzie, także na telefonie | Więcej pracy na start: OAuth w chmurze, baza, sekrety. Naturalny drugi etap po A |
| C | Claude jako „digger”: cotygodniowe zadanie przez connector Spotify + strona z uzasadnieniami | Zero kodu i kluczy | Brak szybkiego odsłuchu, słabe uczenie się |

Właściciel wybrał **A**, bo przyjemność szukania bierze się z szybkiego odsłuchu i natychmiastowej reakcji.

## 5. Projekt

### 5.1 Architektura (decyzja projektanta)

- **Backend: Python 3 + FastAPI**, w `.venv`. Python, bo analiza tempa (librosa) jest w nim najprostsza i najpewniejsza. Jeden proces obsługuje API, logowanie Spotify i zadania w tle.
- **Frontend: React + TypeScript + Vite.** Jedna strona. W trybie deweloperskim Vite przekazuje `/api` do backendu. W trybie „produkcyjnym” FastAPI serwuje zbudowane pliki, wszystko pod jednym adresem `http://127.0.0.1:8787`.
- **Baza: SQLite** (jeden plik `data/digger.db`).
- **Sekrety** (`SPOTIFY_CLIENT_ID`, opcjonalnie `LASTFM_API_KEY`) w `.env`. Plik nigdy nie trafia do repozytorium, w repo jest tylko `.env.example`. Tokeny Spotify (access i refresh) leżą w bazie, a refresh odbywa się automatycznie.
- Nasłuch **tylko na 127.0.0.1**, nigdy na 0.0.0.0.

```
[Przeglądarka: React + Web Playback SDK]
        │  /api/*
[FastAPI] ── Spotify Web API (dane użytkownika, wyszukiwanie, playlisty)
   │      ── Deezer API (podobni artyści, wytwórnie, ISRC, próbki do analizy)
   │      ── MusicBrainz (katalogi wytwórni, remixerzy)
   ├─ worker w tle: budowanie porcji + analiza tempa (librosa)
   └─ SQLite
```

### 5.2 Przepływ użytkownika

1. **Pierwsze uruchomienie:** „Połącz ze Spotify” → logowanie (PKCE) → **import profilu gustu**: top artyści i utwory (3 zakresy), polubione utwory, ostatnio słuchane, utwory z własnych playlist użytkownika. To wszystko trafia do zbioru „znane”.
   *Decyzja projektanta:* playlisty generowane przez Spotify (np. „Twoje ulubione utwory w 2026 roku”) nie są własnością użytkownika, więc API ich nie odda. Dlatego onboarding ma pole **„Dodatkowa playlista-nasiono”**: użytkownik wskazuje jedną ze swoich playlist (np. kopię Wrapped 2026, którą zrobi w aplikacji Spotify przez „zaznacz wszystko → dodaj do playlisty”). Jej utwory dostają najwyższą wagę jako nasiona.
2. **Podział na nurty:** artystów z profilu przypisujemy do „Elektronika” albo „Polskie”. Heurystyka: Spotify `genres` jeśli są, gatunek albumu z Deezera, nazwy po polsku. Na ekranie „Nurty” użytkownik może jednym kliknięciem przenieść artystę lub go wykluczyć. Jego decyzja zawsze wygrywa.
3. **Ekran główny:** wybór nurtu → „Nowa porcja”. Porcja buduje się w tle, a pierwsze utwory pojawiają się, zanim cała jest gotowa.
4. **Odsłuch:** karta utworu (okładka, artysta, tytuł, wytwórnia, rok, BPM, „dlaczego”). Odtwarzanie przez Web Playback SDK zaczyna się od **~35% długości utworu** (ustawiane suwakiem 0–60%).
   - Skróty klawiszowe: `→` / `D` dalej, `↑` / `W` bierz, `Spacja` pauza, `←` przewiń o 20 s wstecz, `S` przewiń o 20 s do przodu.
   - „Bierz” dodaje utwór do playlisty nurtu w Spotify („Digger · Elektronika” / „Digger · Polskie”, tworzone przy pierwszym użyciu, prywatne).
   - Każda decyzja trafia do bazy.
5. **Koniec porcji:** krótkie podsumowanie (ile wziętych, które źródła trafiały) i przycisk „Kolejna porcja”.

Szkic karty:

```
┌───────────────────────────────────────────────┐
│ [okładka]  Lane 8 — Brightest Lights (Extended)│
│            This Never Happened · 2026 · 124 BPM│
│  dlaczego: podobny do Tinlicker i Yotto        │
│  ───────────●──────────────  2:41 / 6:58       │
│   [ ← 20s ]  [ ⏯ ]  [ 20s → ]                  │
│        [ DALEJ  → ]      [ ↑  BIERZ ]          │
└───────────────────────────────────────────────┘
 Nurt: Elektronika · BPM 122–135 · 7/20 · wzięte: 2
```

### 5.3 Skąd biorą się kandydaci (rdzeń aplikacji)

Każdy kandydat ma **źródło** (typ i wartość), które jest jednocześnie jego „dlaczego”.

**Nasiona:** artyści z profilu w danym nurcie, ważeni tak, że top „krótki” > „średni” > „długi” > polubione.

**Źródła dla nurtu „Elektronika”:**
1. **Podobni artyści** (Deezer `artist/{id}/related`) dla nasion. Bierzemy artystów, których **nie ma** w profilu, a z nich najnowsze wydania (Spotify `artists/{id}/albums`, ostatnie ~24 miesiące, single + albumy).
2. **Wytwórnie:** z albumów utworów-nasion (Deezer `album.label`, MusicBrainz jako uzupełnienie). Z wytwórni bierzemy nowe wydania z ostatnich ~12 miesięcy (MusicBrainz `release?label=`) i dopasowujemy je do Spotify.
3. **Remixerzy i współpracownicy:** artyści wymienieni w nasionach (np. „Layton Giordani Remix”, featuring, wspólne wydania). Bierzemy ich inne utwory i remiksy.
4. **„Dwa kroki dalej”:** podobni do podobnych, ale tylko od źródeł, które już dały trafienia. To ma być mniejsza, ryzykowna część porcji.

5. **„Nowe od ulubionych”** (decyzja właściciela): świeże wydania (ostatnie ~6 miesięcy) artystów z profilu, których użytkownik jeszcze nie zna. Stanowią **ok. 20% porcji**, a reszta to artyści spoza profilu. Na karcie mają „dlaczego: nowe od Tinlicker”.

**Źródła dla nurtu „Polskie”:** 1 (podobni artyści), 3 (współpracownicy, featuringi) i 5 (nowe od ulubionych). Bez wytwórni i bez filtru BPM.

**Wykluczenie rapu w nurcie „Polskie”:**
- Artysta jest uznany za rapowego, jeśli jego Spotify `genres` zawierają „rap”, „hip hop”, „trap” lub „drill”, albo albumy w Deezerze mają gatunek „Rap/Hip Hop”.
- Taki artysta nie wchodzi do porcji. Nie służy też za nasiono dla „podobnych artystów”, bo pociągnąłby kolejny rap.
- Utwory nasion zostają. Np. „budzi mnie wiatr” z Edytą Bartosiewicz dalej mówi coś o guście przez współpracowników (Bartosiewicz), ale Kuban nie generuje „podobnych”.
- Użytkownik może ręcznie odblokować artystę na ekranie „Nurty”.

**Wersja utworu (decyzja projektanta):** w nurcie „Elektronika” wybieramy Extended / Original Mix, a Radio Edit tylko wtedy, gdy innej wersji nie ma. Tę wersję odtwarzamy i dodajemy do playlisty.

**Ryzyko do sprawdzenia na samym początku budowy (spike):** czy w tierze Personal działają `GET /albums/{id}/tracks` (lub `GET /albums/{id}`) i `GET /me/playlists`. Jeśli lista utworów albumu nie jest dostępna, utwory wydań pobieramy z Deezera (`album/{id}/tracks`) i dopasowujemy do Spotify jak niżej. To wydłuża budowanie porcji, ale nie zmienia funkcji.

**Dopasowanie do Spotify:** jeśli jest ISRC, wyszukiwanie `isrc:`. Jeśli nie, wyszukiwanie po artyście i tytule, akceptowane tylko przy zgodnym artyście i długości ±3 s. Niedopasowane odrzucamy.

**Filtry (twarde):**
- Odrzucamy wszystko ze zbioru „znane” oraz wszystko już ocenione. Ten sam utwór w innej wersji (Radio Edit / Extended / Original Mix) traktujemy jako znany.
- Maks. **2 utwory jednego artysty na porcję**.
- Elektronika: BPM w zakresie suwaka (±1). Jeśli tempa nie da się zmierzyć, utwór może wejść, ale z etykietą „BPM ?” i najwyżej 3 takie na porcję.
- Utwory krótsze niż 2:00 odrzucamy w nurcie elektronicznym (zwykle intra lub skity).

**Ranking i miks porcji:**
- Wynik kandydata = waga źródła × świeżość × różnorodność (kara za powtarzające się źródło lub wytwórnię w porcji).
- **Waga źródła** startuje od 1.0. Każde „bierz” podnosi wagę źródła, z którego utwór przyszedł, a każde „dalej” lekko ją obniża. Wygładzanie typu Beta (trafienia+1)/(próby+2), żeby jedna decyzja nie przesądzała.
- Miks porcji: ok. 20% „nowe od ulubionych”. Z pozostałych 80%: ok. 60% z najlepszych źródeł, 25% ze średnich, 15% eksploracja („dwa kroki dalej” i nowe wytwórnie). Dzięki temu porcje się nie zapętlają.

### 5.4 Analiza tempa (zastępstwo za `audio-features`)

- Dla kandydatów z nurtu „Elektronika” pobieramy 30-sekundową próbkę z Deezera (po ISRC lub dopasowaniu), liczymy tempo (`librosa.beat.beat_track` / `tempo`) i **od razu usuwamy plik**. Zapisujemy tylko liczbę.
- Korekta oktawy: w muzyce 4/4 wynik spoza 100–150 mnożymy lub dzielimy przez 2, jeśli wtedy trafia w zakres.
- Wynik jest zapisywany w bazie na stałe, więc każdy utwór analizujemy raz.
- Przy okazji liczymy prostą „energię” (średnia RMS). Zapisujemy ją, ale na razie nie używamy w filtrze. To zostawia drogę do późniejszego „Bujometru”.

### 5.5 Model danych (SQLite, w zarysie)

- `auth` — tokeny Spotify i czas wygaśnięcia.
- `artist` — `spotify_id`, `deezer_id`, `mbid`, nazwa, `stream` (elektronika / polskie / wykluczony / null), `stream_locked` (czy ustawił to użytkownik), źródło informacji.
- `track` — `spotify_id`, `isrc`, `deezer_id`, tytuł, artyści, album, wytwórnia, data wydania, długość, `bpm`, `bpm_status` (ok / brak / błąd), `energy`.
- `known_track` — utwory znane z profilu (+ znormalizowany klucz „artysta + tytuł bez wersji” do wykrywania innych wersji).
- `source` — `type` (similar / label / remixer / two_hop), `value`, `stream`, `hits`, `tries`.
- `batch`, `batch_item` — porcje, kolejność, źródło („dlaczego”) każdego utworu.
- `decision` — utwór, porcja, `take` / `skip`, czas.
- `cache_http` — odpowiedzi zewnętrznych API z czasem ważności (Deezer, MusicBrainz: 7 dni, katalogi wytwórni: 1 dzień).

### 5.6 Zachowanie wobec zewnętrznych API

- MusicBrainz: kolejka z limitem 1 zapytanie/s i poprawnym `User-Agent`.
- Deezer: rozsądny limit (≤ 10 zapytań/s) i ponowienie przy błędach 4xx/5xx z wykładniczym opóźnieniem.
- Spotify: obsługa `429` z nagłówkiem `Retry-After`. Wyszukiwanie ma limit 10 wyników, co uwzględniamy w dopasowaniu.
- Cache w bazie, żeby kolejne porcje budowały się w sekundach, a nie w minutach.
- Awaria jednego źródła nie zatrzymuje porcji, tylko ją pomniejsza. Użytkownik dostaje informację, którego źródła zabrakło.

### 5.7 Błędy i przypadki brzegowe

- **Brak Premium lub odtwarzacza SDK** (np. przeglądarka bez DRM/EME): czytelny komunikat. Zapasowo przycisk „Otwórz w Spotify” i przejęcie odtwarzania na inne aktywne urządzenie przez `PUT /me/player/play` z `position_ms`.
- **Wygasły refresh token:** ponowne „Połącz ze Spotify”, bez utraty danych.
- **Pusta porcja** (np. bardzo wąski zakres BPM): komunikat z sugestią poszerzenia zakresu.

### 5.8 Testy

- Testy jednostkowe (pytest): normalizacja tytułów i wykrywanie wersji, korekta oktawy BPM, wagi źródeł i miks porcji, filtry.
- Testy integracji z zewnętrznymi API na **nagranych odpowiedziach** (fixtures), bez sieci w CI.
- Analiza tempa: kilka znanych utworów z oczekiwanym BPM (np. Tinlicker „Reborn” ≈ 127, Nora En Pure „Pretoria” ≈ 125) jako test dymny ręczny (wymaga sieci).
- Ręczna akceptacja: pełna ścieżka od logowania do porcji, „bierz” i sprawdzenia, że utwór jest na playliście w Spotify.

## 6. Co jest ustalone, a co zostaje wykonawcy

**Ustalone z właścicielem:** wariant A (lokalnie), Premium jest, dwa osobne nurty (Elektronika / Polskie), w „Polskich” bez rapu, polscy producenci elektroniki w „Elektronice”, ok. 20% porcji to „nowe od ulubionych”, odsłuch „bierz / dalej”, playlisty w Spotify, „dlaczego” przy każdym utworze, suwak BPM dla elektroniki.

**Decyzje projektanta (do skorygowania):**
- Python/FastAPI + React/Vite + SQLite, port 8787.
- Deezer jako główne źródło podobnych artystów i wytwórni, MusicBrainz jako uzupełnienie, Last.fm opcjonalnie.
- Tempo liczone lokalnie z próbek Deezera.
- Wielkość porcji 20, start odsłuchu od 35%, okno świeżości 24 miesiące (podobni) / 12 miesięcy (wytwórnie), miks 60/25/15.
- Playlisty prywatne, po jednej na nurt.

**Zostawione wykonawcy:** konkretne biblioteki pomocnicze (klient HTTP, ORM vs. czysty SQL), wygląd i style UI, struktura katalogów, szczegóły kolejki zadań w tle.
