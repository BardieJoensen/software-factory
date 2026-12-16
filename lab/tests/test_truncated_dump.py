import sqlite3

from lab import healthy
from lab.truncated_dump import NOTE_NAME, generate, main


def test_dump_is_about_half(tmp_path):
    full = tmp_path / "full"
    healthy.generate(full)
    generate(tmp_path / "cut")
    cut_size = (tmp_path / "cut" / healthy.DUMP_NAME).stat().st_size
    full_size = (full / healthy.DUMP_NAME).stat().st_size
    assert 0.45 <= cut_size / full_size <= 0.55


def test_note_says_truncated(tmp_path):
    generate(tmp_path)
    assert "truncated" in (tmp_path / NOTE_NAME).read_text().lower()


def test_dump_detectably_broken(tmp_path):
    generate(tmp_path)
    dump = tmp_path / healthy.DUMP_NAME
    listed = {}
    for line in (tmp_path / healthy.MANIFEST_NAME).read_text().splitlines():
        digest, name = line.split("  ", 1)
        listed[name] = digest
    assert healthy.sha256_file(dump) != listed[healthy.DUMP_NAME]
    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(dump.read_text())
        complete = conn.execute("SELECT count(*) FROM orders").fetchone() == (100,)
    except sqlite3.Error:
        complete = False
    assert not complete


def test_main(tmp_path):
    assert main([str(tmp_path / "out")]) == 0
    assert (tmp_path / "out" / NOTE_NAME).is_file()
