import pytest

from digger.db import connect
from digger.http import ApiClient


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
