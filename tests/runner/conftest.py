"""Tier 2 helpers: a temporary remote and the runner as a real process.

The fake agent (tests/fakes/fake_agent.py) takes its mode from a line in the
prompt, so a test chooses what the agent does through the task's specification.
"""

import contextlib
import os
import shlex
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from factory.runner import container
from tests.loop.conftest import REPO, free_port, wait_for

OWNER = "BardieJoensen"
SECRET = "test-runner-secret"
FAKE_AGENT = REPO / "tests" / "fakes" / "fake_agent.py"
# Names the runner must never hand to the agent. The tests remove them from the
# environment they inherit, then set them on purpose where a test needs them.
SECRET_NAMES = ["RUNNER_SECRET", "RUNNER_GITHUB_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"]
RUNNER_NAMES = ["FACTORY_OWNER", "RUNNER_REMOTE", "RUNNER_HOME", "RUNNER_TIME_LIMIT"]
RUNNER_NAMES += ["RUNNER_CHECK_LIMIT"]
RUNNER_NAMES += ["RUNNER_AGENT_BIN", "RUNNER_AGENT_MODEL", "CLAUDE_CODE_OAUTH_TOKEN"]
RUNNER_NAMES += ["CLAUDE_CONFIG_DIR", "RUNNER_PORT", "RUNNER_HOST", "RUNNER_AGENT_MODE"]
RUNNER_NAMES += ["RUNNER_PROXY_ALLOW", "RUNNER_AGENT_MEMORY", "RUNNER_AGENT_MOUNTS"]
RUNNER_NAMES += ["RUNNER_CHECK_TIERS"]


def git(*args: str, cwd: Path | None = None, git_dir: Path | None = None) -> str:
    command = ["git", "-c", "commit.gpgsign=false", "-c", "user.name=seed"]
    command += ["-c", "user.email=seed@example.invalid"]
    if git_dir is not None:
        command += ["--git-dir", str(git_dir)]
    done = subprocess.run(command + list(args), cwd=cwd, capture_output=True, text=True)
    assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
    return done.stdout.strip()


@pytest.fixture
def remote(tmp_path: Path) -> Path:
    return make_remote(tmp_path)


# The seeded repository's gate. Tier 1 runs the lab's tests, tier 2 passes and writes down the
# environment it was started with (or fails, when the lab holds `fail-tier-2`), anything else
# is a usage error (exit 2, like the real gate).
GATE = """#!/bin/sh
case "$1" in
  1) exec "{python}" -m pytest -q lab ;;
  2) if [ -e lab/fail-tier-2 ]; then echo "tier 2 refused the change"; exit 1; fi
     exec "{python}" -c "import json, os; json.dump(dict(os.environ), open('gate-env.json','w'))" ;;
  *) echo "usage: scripts/gate.sh [1|2|3]" >&2; exit 2 ;;
esac
"""


def make_remote(tmp_path: Path, gate: str = GATE) -> Path:
    """A bare repository with `main` holding a lab with one passing test and a small gate."""
    bare = tmp_path / "remote.git"
    git("init", "--bare", "-b", "main", str(bare))
    seed = tmp_path / "seed"
    (seed / "lab").mkdir(parents=True)
    (seed / "scripts").mkdir()
    git("init", "-b", "main", cwd=seed)
    (seed / "lab" / "README.md").write_text("# lab\n")
    (seed / "lab" / "test_seed.py").write_text("def test_seed() -> None:\n    assert True\n")
    gate_file = seed / "scripts" / "gate.sh"
    gate_file.write_text(gate.replace("{python}", sys.executable))
    gate_file.chmod(0o755)
    git("add", "-A", cwd=seed)
    git("commit", "-m", "seed", cwd=seed)
    git("push", str(bare), "main", cwd=seed)
    return bare


def read_on_branch(remote: Path, branch: str, path: str) -> str:
    return git("show", f"{branch}:{path}", git_dir=remote)


def has_branch(remote: Path, branch: str) -> bool:
    listed = git("branch", "--list", branch, git_dir=remote)
    return bool(listed)


class Runner:
    """The runner as a real process. `start()` can be called again after `stop()`."""

    def __init__(self, tmp_path: Path, remote: Path, env: dict[str, str]) -> None:
        self.home = tmp_path / "runner-home"
        self.log = tmp_path / "runner.log"
        self.remote = remote
        self.env = env
        self.process: subprocess.Popen | None = None
        self.url = ""
        self.secret = SECRET
        self.in_container = False

    def start(self, **settings: str) -> None:
        port = int(settings.get("RUNNER_PORT") or free_port())
        self.url = f"http://127.0.0.1:{port}"
        agent = f"{shlex.quote(sys.executable)} {shlex.quote(str(FAKE_AGENT))}"
        env = {k: v for k, v in os.environ.items() if k not in SECRET_NAMES + RUNNER_NAMES}
        env.update(
            FACTORY_OWNER=OWNER,
            RUNNER_SECRET=SECRET,
            RUNNER_REMOTE=str(self.remote),
            RUNNER_HOME=str(self.home),
            RUNNER_AGENT_BIN=agent,
            RUNNER_PORT=str(port),
        )
        env.update(self.env)
        env.update(settings)
        self.secret = env["RUNNER_SECRET"]
        self.in_container = env.get("RUNNER_AGENT_MODE") == "container"
        with self.log.open("ab") as log:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "factory.runner"],
                cwd=REPO,
                env=env,
                stdout=log,
                stderr=log,
            )
        wait_for(f"{self.url}/health", process=self.process)

    def stop(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=10)
        # The runner stops what its predecessor left only at its next start. A test's runner
        # is not started again, so an agent or a gate it left behind is stopped here.
        marker = f"CLAUDE_CONFIG_DIR={self.home / 'claude-config'}".encode()
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            try:
                environ = (entry / "environ").read_bytes().split(b"\0")
            except OSError:
                continue
            if marker in environ:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.kill(int(entry.name), signal.SIGKILL)
        if self.in_container:
            ours = f"label=software-factory.runner={self.home}"
            found = subprocess.run(["docker", "ps", "-aq", "--filter", ours], capture_output=True)
            if found.stdout.split():
                subprocess.run(["docker", "rm", "-f", *found.stdout.decode().split()])

    def remove_docker_objects(self) -> None:
        """Remove this home's proxy and network. A test's fixture does it at its end, not `stop`."""
        subprocess.run(["docker", "rm", "-f", container.proxy_name(self.home)], capture_output=True)
        subprocess.run(
            ["docker", "network", "rm", container.network_name(self.home)], capture_output=True
        )

    def kill(self) -> None:
        assert self.process is not None
        self.process.kill()
        self.process.wait(timeout=10)

    def headers(self, secret: str | None) -> dict[str, str]:
        """The runner's own secret by default (""), none at all for None, or the one given."""
        if secret is None:
            return {}
        return {"Authorization": f"Bearer {secret or self.secret}"}

    def get(self, path: str, secret: str | None = "") -> httpx.Response:
        headers = self.headers(secret)
        return httpx.get(self.url + path, headers=headers, timeout=5)

    def post(
        self,
        issue: int,
        mode: str = "done",
        *,
        title: str = "Add a thing",
        author: str = OWNER,
        comments: list[dict[str, str]] | None = None,
        secret: str | None = "",
        body: dict[str, Any] | None = None,
        extra: str = "",
    ) -> httpx.Response:
        task = body or {
            "issue": issue,
            "title": title,
            "author": author,
            "spec": f"Do the thing. SPEC-MARKER\n\n{extra}\nfake-agent-mode: {mode}\n",
            "comments": comments or [],
        }
        return httpx.post(self.url + "/tasks", json=task, headers=self.headers(secret), timeout=5)

    def wait_finished(self, issue: int, run_id: int, seconds: float = 15) -> dict[str, Any]:
        """Poll until the run has ended. After `seconds` return what the runner last said."""
        deadline = time.monotonic() + seconds
        while True:
            run = self.get(f"/results/{issue}").json()
            if run["run_id"] == run_id and run["status"] != "running":
                return run
            if time.monotonic() > deadline:
                return run
            time.sleep(0.1)

    def run_task(self, issue: int, mode: str = "done", seconds: float = 15, **kw: Any) -> dict:
        """Send a task and wait for the result."""
        sent = self.post(issue, mode, **kw)
        assert sent.status_code == 202, f"POST /tasks answered {sent.status_code}: {sent.text}"
        return self.wait_finished(issue, sent.json()["run_id"], seconds)


@pytest.fixture
def start_runner(tmp_path: Path, remote: Path) -> Iterator[Callable[..., Runner]]:
    runners: list[Runner] = []

    def start(subdir: str = "", **settings: str) -> Runner:
        """A runner with its own home, under `subdir` of the test's directory if given."""
        (tmp_path / subdir).mkdir(exist_ok=True)
        runner = Runner(tmp_path / subdir, remote, {})
        runners.append(runner)
        runner.start(**settings)
        return runner

    yield start
    for runner in runners:
        runner.stop()
        runner.remove_docker_objects()
