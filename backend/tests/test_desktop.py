"""Program startowy (Digger.exe): foldery, przeglądarka, jedna instancja, koniec po zamknięciu okna."""
import httpx
import pytest

from digger import desktop

URL = "http://127.0.0.1:8787"
ENV = {"PROGRAMFILES": "C:/PF", "PROGRAMFILES(X86)": "C:/PF86", "LOCALAPPDATA": "C:/Local"}
CHROME = "C:/PF/Google/Chrome/Application/chrome.exe"
USER_CHROME = "C:/Local/Google/Chrome/Application/chrome.exe"
EDGE = "C:/PF86/Microsoft/Edge/Application/msedge.exe"


def test_data_dir_on_windows_and_elsewhere(tmp_path):
    assert desktop.data_dir({"LOCALAPPDATA": str(tmp_path)}) == tmp_path / "Digger"
    assert desktop.data_dir({}).name == "Digger"


@pytest.mark.parametrize("installed,expected", [
    ({CHROME, EDGE}, CHROME), ({USER_CHROME, EDGE}, USER_CHROME), ({EDGE}, EDGE), (set(), None)])
def test_chrome_first_then_edge(installed, expected):
    found = desktop.find_browser(ENV, exists=lambda p: p.as_posix() in installed)
    assert (found.as_posix() if found else None) == expected


def test_browser_opens_app_window_with_own_profile(tmp_path):
    args = desktop.browser_args(desktop.Path(CHROME), URL, tmp_path / "window")
    assert args[0].endswith("chrome.exe") and f"--app={URL}" in args
    assert f"--user-data-dir={tmp_path / 'window'}" in args and "--disable-background-mode" in args


def test_probe(respx_mock):
    route = respx_mock.get(f"{URL}/api/ping")
    route.mock(return_value=httpx.Response(200, json={"app": "digger"}))
    assert desktop.probe(URL) == "digger"
    route.mock(return_value=httpx.Response(404, text="inny program"))
    assert desktop.probe(URL) == "busy"
    route.mock(side_effect=httpx.ReadTimeout("x"))
    assert desktop.probe(URL) == "busy"
    route.mock(side_effect=httpx.ConnectError("x"))
    assert desktop.probe(URL) == "free"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


class Proc:
    def __init__(self, clock, lasts):
        self.clock, self.lasts = clock, lasts

    def wait(self):
        self.clock.t += self.lasts
        return 0


def test_closing_the_window_ends_the_program(tmp_path):
    clock = Clock()
    desktop.run_window([EDGE], last_seen=lambda: clock.t, popen=lambda a: Proc(clock, 600), clock=clock,
                       sleep=clock.sleep)
    assert clock.t == 1600  # bez dodatkowego czekania


def test_handed_off_window_is_watched_by_page_pings():
    clock = Clock()
    pings_until = 1000 + 500
    desktop.run_window([EDGE], last_seen=lambda: min(clock.t, pings_until), popen=lambda a: Proc(clock, 1),
                       clock=clock, sleep=clock.sleep)
    assert pings_until + desktop.IDLE_S <= clock.t <= pings_until + desktop.IDLE_S + 10
    assert desktop.IDLE_S >= 150  # Chrome w tle dławi timery do ~1 na minutę


def test_no_browser_uses_default_one_and_waits_for_silence():
    clock, opened = Clock(), []
    desktop.run_window(None, url=URL, last_seen=lambda: 1000.0, open_default=opened.append, clock=clock,
                       sleep=clock.sleep)
    assert opened == [URL] and clock.t >= 1000 + desktop.IDLE_S


def test_second_start_only_opens_a_window(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(desktop, "probe", lambda url: "digger")
    monkeypatch.setattr(desktop, "open_window", lambda browser, url, profile: opened.append(url))
    monkeypatch.setattr(desktop, "serve", lambda *a: pytest.fail("nie wolno startować drugiego serwera"))
    assert desktop.main([]) == 0 and opened == [URL]


def test_port_taken_by_something_else_explains_itself(tmp_path, monkeypatch):
    shown = []
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(desktop, "probe", lambda url: "busy")
    monkeypatch.setattr(desktop, "show_error", shown.append)
    assert desktop.main([]) == 1 and "8787" in shown[0]


def test_crash_is_reported_with_log_path(tmp_path, monkeypatch):
    shown = []
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(desktop, "probe", lambda url: "free")
    monkeypatch.setattr(desktop, "serve", lambda *a: 1 / 0)
    monkeypatch.setattr(desktop, "show_error", shown.append)
    assert desktop.main([]) == 1 and "digger.log" in shown[0]
    assert "ZeroDivisionError" in (tmp_path / "Digger" / "digger.log").read_text(encoding="utf-8")


def test_self_test_runs_server_and_counts_bpm(tmp_path):
    dist = tmp_path / "frontend"
    dist.mkdir()
    (dist / "index.html").write_text("<title>Digger</title>", encoding="utf-8")
    desktop.self_test(dist, tmp_path / "work")


def test_self_test_fails_without_frontend(tmp_path):
    with pytest.raises(RuntimeError, match="frontend"):
        desktop.self_test(tmp_path / "nie-ma", tmp_path / "work")


def test_failed_self_test_does_not_open_a_dialog(tmp_path, monkeypatch):
    # w CI nikt nie kliknie „OK” — okienko zawiesiłoby build
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(desktop, "resource_dir", lambda: tmp_path / "nie-ma")
    monkeypatch.setattr(desktop, "show_error", lambda m: pytest.fail("okienko w trybie --self-test"))
    assert desktop.main(["--self-test"]) == 1
