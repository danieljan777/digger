from digger.db import connect


def test_connect_creates_all_tables(tmp_path):
    conn = connect(tmp_path / "x" / "d.db")
    names = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    assert {"auth", "settings", "artist", "track", "known_track", "source", "batch",
            "batch_item", "decision", "playlist", "cache_http"} <= names


def test_connect_is_idempotent(tmp_path):
    connect(tmp_path / "d.db").close()
    connect(tmp_path / "d.db").close()


def test_rows_are_dict_like(tmp_path):
    conn = connect(tmp_path / "d.db")
    conn.execute("insert into artist(name) values ('Tinlicker')")
    row = conn.execute("select name from artist").fetchone()
    assert row["name"] == "Tinlicker"
