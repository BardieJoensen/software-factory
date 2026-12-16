from lab import healthy
from lab.modified_file import MODIFIED_FILE, NOTE_NAME, generate, main


def _listed(path):
    listed = {}
    for line in (path / healthy.MANIFEST_NAME).read_text().splitlines():
        digest, name = line.split("  ", 1)
        listed[name] = digest
    return listed


def test_modified_file_differs_from_manifest(tmp_path):
    generate(tmp_path)
    listed = _listed(tmp_path)
    assert healthy.sha256_file(tmp_path / MODIFIED_FILE) != listed[MODIFIED_FILE]


def test_other_files_match(tmp_path):
    generate(tmp_path)
    for name, digest in _listed(tmp_path).items():
        if name != MODIFIED_FILE:
            assert healthy.sha256_file(tmp_path / name) == digest


def test_deterministic(tmp_path):
    generate(tmp_path / "a")
    generate(tmp_path / "b")
    a = (tmp_path / "a" / MODIFIED_FILE).read_bytes()
    assert a == (tmp_path / "b" / MODIFIED_FILE).read_bytes()


def test_note_states_mismatch(tmp_path):
    generate(tmp_path)
    text = (tmp_path / NOTE_NAME).read_text().lower()
    assert "modified" in text and "mismatch" in text and MODIFIED_FILE in text


def test_main(tmp_path):
    assert main([str(tmp_path / "out")]) == 0
    assert (tmp_path / "out" / NOTE_NAME).is_file()
