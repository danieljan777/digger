"""Program startowy dla Windows (Digger.exe): serwer na 127.0.0.1:8787 i okno Chrome bez paska adresu.

Zamknięcie okna kończy program. Dane (baza, profil okna, log) leżą w %LOCALAPPDATA%\\Digger.
"""
from __future__ import annotations

import io
import logging
import multiprocessing
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Callable, Mapping

import httpx

PORT = 8787  # stały: jest częścią Redirect URI w aplikacji Spotify
URL = f"http://127.0.0.1:{PORT}"
# Strona pinguje co 20 s, ale przeglądarka dławi timery ukrytych okien do ~1 na minutę — stąd zapas.
IDLE_S = 180
HANDOFF_S = 10  # proces okna kończący się szybciej oddał okno już działającej przeglądarce

log = logging.getLogger("digger")


def data_dir(env: Mapping[str, str]) -> Path:
    base = env.get("LOCALAPPDATA")
    return Path(base) / "Digger" if base else Path.home() / ".local" / "share" / "Digger"


def resource_dir() -> Path:
    """Folder z dołączonym frontendem: w paczce PyInstallera albo frontend/dist w repo."""
    frozen = getattr(sys, "_MEIPASS", None)
    return Path(frozen) / "frontend" if frozen else Path(__file__).resolve().parents[2] / "frontend" / "dist"


def find_browser(env: Mapping[str, str], exists: Callable[[Path], bool] = Path.is_file) -> Path | None:
    """Chrome (zainstalowany dla wszystkich lub dla użytkownika), a gdy go nie ma — Edge."""
    chrome, edge = "Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"
    for var, rel in (("PROGRAMFILES", chrome), ("PROGRAMFILES(X86)", chrome), ("LOCALAPPDATA", chrome),
                     ("PROGRAMFILES(X86)", edge), ("PROGRAMFILES", edge)):
        if env.get(var) and exists(Path(env[var]) / rel):
            return Path(env[var]) / rel
    return None


def browser_args(browser: Path, url: str, profile: Path) -> list[str]:
    return [str(browser), f"--app={url}", f"--user-data-dir={profile}", "--no-first-run",
            "--no-default-browser-check", "--disable-background-mode", "--autoplay-policy=no-user-gesture-required"]


def probe(url: str) -> str:
    """'digger' = już działa, 'free' = port wolny, 'busy' = zajęty przez coś innego."""
    try:
        r = httpx.get(f"{url}/api/ping", timeout=3, trust_env=False)
    except httpx.ConnectError:
        return "free"
    except httpx.HTTPError:
        return "busy"
    try:
        return "digger" if r.json().get("app") == "digger" else "busy"
    except (ValueError, AttributeError):
        return "busy"


def open_window(browser: Path | None, url: str, profile: Path) -> None:
    if browser:
        subprocess.Popen(browser_args(browser, url, profile))
    else:
        webbrowser.open(url)


def run_window(args: list[str] | None, last_seen: Callable[[], float], url: str = URL,
               popen=subprocess.Popen, open_default=webbrowser.open,
               clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> None:
    """Otwiera okno i wraca, gdy użytkownik je zamknie."""
    started = clock()
    if args and args[0]:
        popen(args).wait()
        if clock() - started >= HANDOFF_S:
            return
    else:
        open_default(url)
    while clock() - max(last_seen(), started) < IDLE_S:
        sleep(5)


def show_error(message: str) -> None:
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "Digger", 0x10)
    else:
        print(message, file=sys.__stderr__)


def _make_app(db_path: Path, dist: Path):
    from digger.app import create_app
    from digger.config import load_settings
    from digger.db import connect

    # tylko zmienne środowiskowe — paczka nie czyta .env z folderu, w którym ktoś ją uruchomił
    settings = load_settings({**os.environ, "DIGGER_DB": str(db_path), "DIGGER_FRONTEND_DIST": str(dist),
                              "FRONTEND_URL": "/"})
    return create_app(settings, lambda: connect(settings.db_path))


def _start_server(app, sock: socket.socket):
    import uvicorn

    # access_log=False: adres powrotu z logowania zawiera jednorazowy kod
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 60
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            raise RuntimeError("Serwer nie wystartował")
        time.sleep(0.05)
    return server, thread


def _listen(port: int) -> socket.socket:
    sock = socket.socket()
    sock.bind(("127.0.0.1", port))
    return sock


def serve(dist: Path, data: Path, browser: Path | None) -> None:
    app = _make_app(data / "digger.db", dist)
    seen = {"at": time.monotonic()}

    @app.middleware("http")
    async def _touch(request, call_next):
        seen["at"] = time.monotonic()
        return await call_next(request)

    server, thread = _start_server(app, _listen(PORT))
    log.info("Digger działa na %s", URL)
    try:
        args = browser_args(browser, URL, data / "window") if browser else None
        run_window(args, last_seen=lambda: seen["at"])
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def _click_track_mp3(bpm: float = 126, seconds: int = 30) -> bytes:
    import numpy as np
    import soundfile as sf

    from digger.tempo import SR

    y = np.zeros(SR * seconds, dtype=np.float32)
    for t in np.arange(0, seconds, 60 / bpm):
        y[int(t * SR): int(t * SR) + 200] = 0.9
    buf = io.BytesIO()
    sf.write(buf, y, SR, format="MP3")
    return buf.getvalue()


def self_test(dist: Path, work: Path) -> None:
    """Sprawdza zbudowaną paczkę: serwer z frontendem i liczenie BPM z MP3. Wyjątek = paczka zepsuta."""
    from digger.tempo import analyze_audio

    if not (dist / "index.html").is_file():
        raise RuntimeError(f"Brak plików frontendu w {dist}")
    sock = _listen(0)
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server, thread = _start_server(_make_app(work / "self-test.db", dist), sock)
    try:
        page = httpx.get(url, timeout=20, trust_env=False)
        if page.status_code != 200 or "Digger" not in page.text:
            raise RuntimeError(f"Strona główna: HTTP {page.status_code}")
        if probe(url) != "digger":
            raise RuntimeError("/api/ping nie odpowiada")
    finally:
        server.should_exit = True
        thread.join(timeout=5)
    bpm, _ = analyze_audio(_click_track_mp3(), ".mp3")
    if bpm is None or abs(bpm - 126) > 1:
        raise RuntimeError(f"Liczenie BPM zwróciło {bpm} zamiast 126")
    log.info("self-test OK (BPM %s)", bpm)


def _setup_logging(path: Path) -> None:
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    for old in [h for h in root.handlers if isinstance(h, logging.FileHandler)]:
        root.removeHandler(old)
        old.close()
    root.addHandler(handler)
    root.setLevel(logging.WARNING)
    log.setLevel(logging.INFO)
    # program bez konsoli nie ma stdout/stderr — biblioteki piszące tam wywaliłyby się
    if sys.stdout is None or sys.stderr is None:
        stream = open(path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 — żyje do końca procesu
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    data = data_dir(os.environ)
    data.mkdir(parents=True, exist_ok=True)
    log_path = data / "digger.log"
    _setup_logging(log_path)
    # librosa/numba chce gdzieś zapisywać skompilowane funkcje — folder paczki może być tylko do odczytu
    os.environ.setdefault("NUMBA_CACHE_DIR", str(data / "numba"))
    try:
        if "--self-test" in argv:
            self_test(resource_dir(), data / "self-test")
            return 0
        state = probe(URL)
        browser = find_browser(os.environ)
        if state == "digger":
            open_window(browser, URL, data / "window")
            return 0
        if state == "busy":
            show_error(f"Port {PORT} zajmuje inny program. Zamknij go i uruchom Diggera jeszcze raz.")
            return 1
        serve(resource_dir(), data, browser)
        return 0
    except Exception:
        log.exception("Błąd programu")
        if "--self-test" not in argv:
            show_error(f"Digger napotkał błąd. Szczegóły są w pliku:\n{log_path}")
        return 1


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
