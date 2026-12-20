import pytest

from digger.db import connect
import digger.http as http_mod
from digger.http import ApiClient


@pytest.fixture(autouse=True)
def _reset_http_globals():
    """Limitery i blokady dziennych limitów są globalne dla procesu — każdy test zaczyna od czystej karty."""
    http_mod._BLOCKED.clear()
    http_mod._LIMITERS.clear()
    yield


@pytest.fixture
def db(tmp_path):
    conn = connect(tmp_path / "test.db")
    yield conn
    conn.close()


@pytest.fixture
def client_factory(db):
    def make(**kw):
        sleeps: list[float] = []
        kw.setdefault("base_url", "https://api.test")
        client = ApiClient(db, sleep=sleeps.append, **kw)
        return client, sleeps
    return make
