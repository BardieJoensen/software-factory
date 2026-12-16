from lab.empty_dump import NOTE_NAME, generate, main
from lab.healthy import DUMP_NAME, MANIFEST_NAME, sha256_file


def test_dump_is_zero_bytes(tmp_path):
    generate(tmp_path)
    assert (tmp_path / DUMP_NAME).stat().st_size == 0


def test_note_says_empty(tmp_path):
    generate(tmp_path)
    note = (tmp_path / NOTE_NAME).read_text().lower()
    assert "empty" in note and "successful" in note


def test_manifest_verifies(tmp_path):
    generate(tmp_path)
    for line in (tmp_path / MANIFEST_NAME).read_text().splitlines():
        digest, name = line.split("  ", 1)
        assert sha256_file(tmp_path / name) == digest


def test_main(tmp_path):
    assert main([str(tmp_path / "out")]) == 0
