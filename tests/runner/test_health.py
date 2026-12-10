"""Tier 2: the runner starts as a real process and answers."""

import os
import subprocess
import sys

import httpx

from tests.loop.conftest import REPO, free_port, wait_for


def test_the_runner_process_answers_health() -> None:
    port = free_port()
    process = subprocess.Popen(
        [sys.executable, "-m", "factory.runner"],
        cwd=REPO,
        env={**os.environ, "RUNNER_PORT": str(port)},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        wait_for(f"http://127.0.0.1:{port}/health", process=process)
        assert httpx.get(f"http://127.0.0.1:{port}/health", timeout=5).json() == {"status": "ok"}
    finally:
        process.terminate()
        process.wait(timeout=10)
