import sqlite3

from lab.healthy import DB_NAME, DUMP_NAME, MANIFEST_NAME, generate, main, sha256_file


def test_layout_and_manifest(tmp_path):
    generate(tmp_path)
    assert (tmp_path / DB_NAME).is_file()
    assert (tmp_path / DUMP_NAME).is_file()
    assert len(list(tmp_path.glob("notes/*.txt"))) >= 3
    entries = (tmp_path / MANIFEST_NAME).read_text().splitlines()
    names = set()
    for line in entries:
        digest, name = line.split("  ", 1)
        assert sha256_file(tmp_path / name) == digest
        names.add(name)
    assert {DB_NAME, DUMP_NAME} <= names
    assert MANIFEST_NAME not in names


def test_db_valid(tmp_path):
    generate(tmp_path)
    conn = sqlite3.connect(tmp_path / DB_NAME)
    assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert conn.execute("SELECT count(*) FROM orders").fetchone() == (100,)
    conn.close()


def test_dump_matches_db(tmp_path):
    generate(tmp_path)
    restored = sqlite3.connect(":memory:")
    restored.executescript((tmp_path / DUMP_NAME).read_text())
    orig = sqlite3.connect(tmp_path / DB_NAME)
    for sql in ("SELECT * FROM customers ORDER BY id", "SELECT * FROM orders ORDER BY id"):
        assert restored.execute(sql).fetchall() == orig.execute(sql).fetchall()
    schema = "SELECT name, sql FROM sqlite_master ORDER BY name"
    assert restored.execute(schema).fetchall() == orig.execute(schema).fetchall()


def test_reproducible(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    generate(a)
    generate(b)
    assert (a / MANIFEST_NAME).read_bytes() == (b / MANIFEST_NAME).read_bytes()


def test_main(tmp_path):
    assert main([str(tmp_path / "out")]) == 0
