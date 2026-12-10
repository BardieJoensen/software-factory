"""Tier 1: no tracked file carries something shaped like a real token."""

import subprocess

from tests.static.workflow_lint import REPO, SECRET_PATTERNS


def tracked_files() -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    )
    return [name for name in listed.stdout.splitlines() if name]


def test_no_token_shaped_strings_in_the_repository() -> None:
    files = tracked_files()
    assert files, "git listed no files; the scan would pass on nothing"

    found = []
    for name in files:
        path = REPO / name
        if not path.is_file():
            continue
        try:
            text = path.read_text()
        except UnicodeDecodeError:
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                found.append(f"{name}: matches {pattern.pattern}")
    assert found == []


def test_env_files_are_ignored() -> None:
    ignored = subprocess.run(
        ["git", "check-ignore", "--no-index", "-q", ".env"], cwd=REPO, capture_output=True
    )
    assert ignored.returncode == 0, ".env is not ignored"
