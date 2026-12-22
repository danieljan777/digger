# Digger jako aplikacja na Windows — projekt

Data: 2026-12-22. Gałąź: `feature/windows-app`.

## Po co

Przekazać Diggera drugiej osobie z Windows. Ma rozpakować paczkę, kliknąć, zalogować się na **swoje** konto
Spotify i kopać z **własnego** gustu. Bez Pythona, Node i edytowania plików.

## Warianty

| Wariant | Kompromis |
|---|---|
| A. `Digger.exe` (PyInstaller) + okno Chrome w trybie aplikacji | bez przepisywania; duża paczka, budowanie na Windows |
| B. Skrypt instalujący Pythona i Node | mało pracy, kłopotliwe dla odbiorcy |
| C. Electron / Tauri | prawdziwy instalator; dużo pracy, Electron bez DRM nie zagra przez Web Playback SDK |

**Wybrany: A**, z Chrome jako przeglądarką (odbiorca ma go zainstalowanego).

## Zakres

1. **Uruchamianie.** `Digger.exe` startuje serwer na `127.0.0.1:8787` i otwiera Chrome (`--app=…`, własny
   `--user-data-dir`); gdy Chrome'a nie ma, Edge (jest w każdym Windows). Zamknięcie okna kończy program. Drugie uruchomienie tylko otwiera okno działającej
   instancji. Port zajęty przez coś innego → czytelny komunikat (port jest częścią Redirect URI, nie zmieniamy go).
2. **Pierwsze uruchomienie.** Brak Client ID → ekran z krótką instrukcją (Redirect URI do skopiowania) i polem
   na Client ID. Zapis w bazie. `.env` / zmienne środowiskowe nadal działają i mają pierwszeństwo (Linux bez zmian).
   Client ID można zmienić z ekranu „Połącz ze Spotify”.
3. **Logowanie.** Niezalogowany → istniejący ekran „Połącz ze Spotify”. Po zalogowaniu i pierwszym imporcie jak dziś.
4. **Wyloguj.** Przycisk w górnym pasku, z potwierdzeniem. Usuwa tokeny i wszystko, co należy do profilu:
   artystów, utwory, porcje, decyzje, statystyki źródeł, znane utwory, identyfikatory playlist, ustawienia
   odsłuchu. Zostają: Client ID i cache katalogu. Playlisty w Spotify zostają. Logowanie pyta o zgodę na nowo
   (`show_dialog=true`), żeby dało się zmienić konto. Gdy porcja się buduje, wylogowanie czeka
   (komunikat „porcja się buduje”), żeby wątek w tle nie dopisał danych po wyczyszczeniu.
5. **Dane** w `%LOCALAPPDATA%\Digger\` (baza, profil okna, `digger.log`), poza folderem programu —
   podmiana paczki nie kasuje gustu.
6. **Paczka.** GitHub Actions na `windows-latest`: testy, build frontendu, PyInstaller (folder spakowany do zip).
   Uruchamiane ręcznie. W paczce nie ma `.env`, bazy ani Twoich danych.

## Czego nie robimy (non-goals)

- instalatora, autoaktualizacji, podpisu cyfrowego (SmartScreen pokaże ostrzeżenie: „Więcej informacji → Uruchom mimo to”),
- kilku profili naraz na jednym koncie Windows,
- nowych nurtów: nadal tylko **Elektronika** i **Polskie** (bez polskiego rapu). Osoba słuchająca głównie czegoś
  innego dostanie mało albo nic,
- macOS i pakowania na Linuksa.

## Ograniczenia z zewnątrz

- Spotify, tryb deweloperski: właściciel aplikacji musi mieć Premium, maks. 5 dopisanych użytkowników na Client ID;
  konto odbiorcy trzeba dopisać w User Management (albo odbiorca zakłada własną aplikację).
- Odsłuch w oknie wymaga Premium.

## Ryzyka (sprawdzane najpierw)

1. PyInstaller + librosa/numba: czy zbudowany `.exe` w ogóle liczy BPM. Test w CI: tryb `--self-test`
   analizujący wygenerowany sygnał.
2. Przeglądarka potrafi zostać w tle po zamknięciu okna, więc program mógłby się nie kończyć. Okno uruchamiamy z
   wyłączonym trybem tła; jeśli to nie wystarczy, serwer kończy się, gdy strona przestaje się odzywać.
3. Web Playback SDK w oknie Chrome `--app`: da się sprawdzić tylko na prawdziwym Windows, ręcznie.

## Testy

- pytest: konfiguracja bez Client ID, zapis i odczyt Client ID, wylogowanie (czyści profil, zostawia Client ID),
  ścieżki danych na Windows, wybór „uruchom / tylko otwórz okno / port zajęty”.
- CI na Windows: cały zestaw + `--self-test` zbudowanej paczki.
- Ręcznie na Windows: logowanie, import, porcja, dźwięk, „Bierz”, wylogowanie, drugie konto.

## Zostawione wykonawcy

Nazwy plików i endpointów, układ ekranu pierwszego uruchomienia (w stylu istniejącego „Połącz”).
