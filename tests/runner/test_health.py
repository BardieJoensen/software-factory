"""Tier 2: the runner starts as a real process and answers."""

from collections.abc import Callable

import httpx

from tests.runner.conftest import Runner


def test_the_runner_process_answers_health(start_runner: Callable[..., Runner]) -> None:
    runner = start_runner()
    assert httpx.get(f"{runner.url}/health", timeout=5).json() == {"status": "ok"}
