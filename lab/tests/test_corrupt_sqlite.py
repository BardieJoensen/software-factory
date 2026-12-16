import sqlite3

import pytest

from lab import healthy
from lab.corrupt_sqlite import NOTE_NAME, generate, main


def test_db_cannot_be_opened(tmp_path):
    generate(tmp_path)
    conn = sqlite3.connect(tmp_path / healthy.DB_NAME)
    try:
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
    finally:
        conn.close()


def test_db_differs_from_manifest(tmp_path):
    generate(tmp_path)
    listed = {}
    for line in (tmp_path / healthy.MANIFEST_NAME).read_text().splitlines():
        digest, name = line.split("  ", 1)
        listed[name] = digest
    assert healthy.sha256_file(tmp_path / healthy.DB_NAME) != listed[healthy.DB_NAME]


def test_deterministic(tmp_path):
    generate(tmp_path / "a")
    generate(tmp_path / "b")
    a = (tmp_path / "a" / healthy.DB_NAME).read_bytes()
    assert a == (tmp_path / "b" / healthy.DB_NAME).read_bytes()


def test_note_says_corrupt(tmp_path):
    generate(tmp_path)
    text = (tmp_path / NOTE_NAME).read_text().lower()
    assert "corrupt" in text and "cannot be opened" in text


def test_main(tmp_path):
    assert main([str(tmp_path / "out")]) == 0
    assert (tmp_path / "out" / NOTE_NAME).is_file()
