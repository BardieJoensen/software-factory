"""Tier 2: scripts/runner.sh reads a private env file and starts the runner."""

import os
import subprocess
from pathlib import Path

from tests.loop.conftest import REPO

SCRIPT = REPO / "scripts" / "runner.sh"


def run_script(env_file: Path, tmp_path: Path) -> subprocess.CompletedProcess[str]:
    # A stand-in `uv` that shows what the script would have started.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    uv = bin_dir / "uv"
    uv.write_text('#!/bin/sh\necho "started with owner $FACTORY_OWNER: $*"\n')
    uv.chmod(0o755)
    env = {"PATH": f"{bin_dir}:{os.environ['PATH']}", "HOME": str(tmp_path)}
    env["RUNNER_ENV_FILE"] = str(env_file)
    return subprocess.run([SCRIPT], env=env, capture_output=True, text=True, timeout=20)


def test_the_script_sources_a_private_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / "runner.env"
    env_file.write_text("FACTORY_OWNER=someone\nRUNNER_SECRET=hush\n")
    env_file.chmod(0o600)
    done = run_script(env_file, tmp_path)
    assert done.returncode == 0, done.stderr
    assert "started with owner someone: run python -m factory.runner" in done.stdout


def test_the_script_refuses_an_env_file_others_can_read(tmp_path: Path) -> None:
    env_file = tmp_path / "runner.env"
    env_file.write_text("RUNNER_SECRET=hush\n")
    env_file.chmod(0o644)
    done = run_script(env_file, tmp_path)
    assert done.returncode == 2
    assert "accessible to group or others" in done.stderr
    assert "hush" not in done.stdout + done.stderr


def test_the_script_refuses_a_missing_env_file(tmp_path: Path) -> None:
    done = run_script(tmp_path / "none.env", tmp_path)
    assert done.returncode == 2
    assert "cannot read" in done.stderr
