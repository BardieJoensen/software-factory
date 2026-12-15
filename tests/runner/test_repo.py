"""Tier 2: the runner's git helpers, without a runner process or a network."""

import subprocess
import time
from dataclasses import replace
from pathlib import Path

import pytest

from factory.runner.config import Config
from factory.runner.repo import CREDENTIAL_HELPER, GitError, Repo, error_message

TOKEN = "github_pat_" + "Ab1" * 20  # built here so the secret scan does not see a literal


def config(tmp_path: Path, token: str | None = TOKEN) -> Config:
    environ = {
        "FACTORY_OWNER": "BardieJoensen",
        "RUNNER_SECRET": "s",
        "RUNNER_REMOTE": str(tmp_path / "remote.git"),
        "RUNNER_HOME": str(tmp_path / "home"),
        "PATH": "/usr/bin:/bin",
    }
    if token:
        environ["RUNNER_GITHUB_TOKEN"] = token
    return Config.from_env(environ)


def test_the_credential_helper_hands_git_the_runners_token() -> None:
    # Git runs the helper itself on a real push. Here `git credential fill` asks it
    # directly, so a typo in the helper fails the gate instead of the first live push.
    filled = subprocess.run(
        ["git", "-c", "credential.helper=", "-c", CREDENTIAL_HELPER, "credential", "fill"],
        input="protocol=https\nhost=github.com\n\n",
        env={
            "PATH": "/usr/bin:/bin",
            "RUNNER_GITHUB_TOKEN": TOKEN,
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
        },
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert filled.returncode == 0, filled.stderr
    assert f"password={TOKEN}" in filled.stdout.splitlines(), "the helper did not give the token"
    assert "username=x-access-token" in filled.stdout.splitlines()


def test_a_git_error_never_shows_the_token() -> None:
    # Long enough that cutting the message before masking would leave half a token.
    stderr = "fatal: " + "a" * 10 + TOKEN + "b" * 290
    args = ("-c", "user.name=x", "-c", "user.email=y", "commit", "-m", "issue-1: t")
    message = error_message(args, stderr, TOKEN)
    pieces = [TOKEN[i : i + 12] for i in range(0, len(TOKEN) - 12)]
    assert not any(piece in message for piece in pieces), "a git error message showed the token"
    assert message.startswith("git commit failed"), message


def test_a_git_command_that_hangs_is_stopped(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    repo = Repo(replace(config(tmp_path, token=None), git_timeout=1))
    started = time.monotonic()
    # An alias that runs a shell command stands in for a fetch that stalls.
    with pytest.raises(GitError, match="did not finish"):
        repo.git("-c", "alias.stall=!sleep 30", "stall")
    assert time.monotonic() - started < 10, "the git time limit did not stop the command"


def test_a_directory_at_dot_git_is_replaced_by_the_pointer_file(tmp_path: Path) -> None:
    settings = config(tmp_path)
    (settings.work / ".git" / "hooks").mkdir(parents=True)
    (settings.work / ".git" / "hooks" / "pre-commit").write_text("#!/bin/sh\n")

    Repo(settings).point_to_git_dir()

    pointer = settings.work / ".git"
    assert pointer.is_file(), "a directory the agent made at .git was left in place"
    assert pointer.read_text() == f"gitdir: {settings.git_dir}\n", "the .git pointer is not ours"
