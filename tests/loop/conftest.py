"""Tier 3: the workflow JSON from the repository, run in a disposable n8n.

The n8n container shares the host's network, so `127.0.0.1` inside it is this
machine and the fakes can listen on loopback only. Nothing is published and no
firewall rule is needed. `host.docker.internal` is mapped to loopback as well,
so a workflow can use the same host name here as on the developer's n8n.
"""

import json
import socket
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / "factory" / "n8n"
N8N_IMAGE = "n8nio/n8n:2.46.4"
OWNER = "BardieJoensen"
GITHUB_CREDENTIAL = {"id": "factoryGithub001", "name": "GitHub (factory)"}


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for(url: str, seconds: float = 15, process: subprocess.Popen | None = None) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            raise RuntimeError(f"the process behind {url} exited with {process.returncode}")
        try:
            if httpx.get(url, timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"no answer from {url} after {seconds} s")


class FakeGitHub:
    def __init__(self, port: int) -> None:
        self.url = f"http://127.0.0.1:{port}"

    def seed(self, issues: list[dict[str, Any]], comments: dict[int, list] | None = None) -> None:
        body = {"token_user": OWNER, "issues": issues, "comments": comments or {}}
        httpx.post(f"{self.url}/_seed", json=body, timeout=5).raise_for_status()

    def state(self) -> dict[str, Any]:
        return httpx.get(f"{self.url}/_state", timeout=5).json()

    def label_history(self, number: int) -> list[list[str]]:
        """Every label list the factory set on the issue, in order."""
        log = self.state()["log"]
        return [e["labels"] for e in log if e["issue"] == number and e["action"] == "labels"]

    def comments(self, number: int) -> list[str]:
        log = self.state()["log"]
        return [e["body"] for e in log if e["issue"] == number and e["action"] == "comment"]

    def actions(self, number: int) -> list[str]:
        """Every kind of write the factory made to the issue, in order."""
        return [e["action"] for e in self.state()["log"] if e["issue"] == number]


@pytest.fixture(scope="session")
def github() -> Iterator[FakeGitHub]:
    port = free_port()
    process = subprocess.Popen(
        [sys.executable, "-m", "tests.fakes.fake_github", "--port", str(port)],
        cwd=REPO,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        fake = FakeGitHub(port)
        wait_for(f"{fake.url}/_health", process=process)
        yield fake
    finally:
        process.terminate()
        process.wait(timeout=10)


class N8n:
    """A throwaway n8n: one Docker volume, one container per command."""

    def __init__(self, volume: str, fixtures: Path) -> None:
        self.volume = volume
        self.fixtures = fixtures

    def run(self, *args: str, timeout: int = 180) -> subprocess.CompletedProcess[str]:
        name = f"factory-gate-{uuid.uuid4().hex[:12]}"
        command = [
            "docker", "run", "--rm", "--name", name,
            "--network", "host",
            "--add-host", "host.docker.internal:127.0.0.1",
            "-v", f"{self.volume}:/home/node/.n8n",
            "-v", f"{WORKFLOWS}:/workflows:ro",
            "-v", f"{self.fixtures}:/fixtures:ro",
            # On the host network n8n's task broker would take the host's port 5679,
            # and two gates at once would collide. Give every run its own port.
            "-e", f"N8N_RUNNERS_BROKER_PORT={free_port()}",
            "-e", "N8N_DIAGNOSTICS_ENABLED=false",
            "-e", "N8N_VERSION_NOTIFICATIONS_ENABLED=false",
            "-e", "N8N_TEMPLATES_ENABLED=false",
            N8N_IMAGE, *args,
        ]  # fmt: skip
        try:
            return subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            # The timeout stops the docker client, not the container.
            subprocess.run(["docker", "rm", "-f", name], capture_output=True)
            raise RuntimeError(f"n8n {' '.join(args)} did not finish in {timeout} s") from None

    def execute(self, workflow_id: str) -> subprocess.CompletedProcess[str]:
        """Run a workflow once from its manual trigger. Fails the test if n8n reports an error."""
        result = self.run("execute", f"--id={workflow_id}")
        output = result.stdout + result.stderr
        assert result.returncode == 0, f"n8n execute {workflow_id} failed:\n{output}"
        assert "Execution was successful" in output, f"n8n execute {workflow_id}:\n{output}"
        return result


@pytest.fixture(scope="session")
def n8n(github: FakeGitHub, tmp_path_factory: pytest.TempPathFactory) -> Iterator[N8n]:
    workflows = sorted(WORKFLOWS.glob("*.json"))
    assert workflows, f"no workflow JSON in {WORKFLOWS}"

    fixtures = tmp_path_factory.mktemp("n8n-fixtures")
    credentials = [
        {
            **GITHUB_CREDENTIAL,
            "type": "githubApi",
            "data": {"server": github.url, "user": OWNER, "accessToken": "not-a-real-token"},
        }
    ]
    (fixtures / "credentials.json").write_text(json.dumps(credentials))
    # The container's user is not the user running the tests (in CI the ids differ).
    fixtures.chmod(0o755)
    (fixtures / "credentials.json").chmod(0o644)

    # Pull outside the per-command timeout, so a slow download is not mistaken for a hang.
    present = subprocess.run(["docker", "image", "inspect", N8N_IMAGE], capture_output=True)
    if present.returncode != 0:
        pulled = subprocess.run(
            ["docker", "pull", "-q", N8N_IMAGE], capture_output=True, text=True, timeout=900
        )
        assert pulled.returncode == 0, f"could not pull {N8N_IMAGE}:\n{pulled.stderr}"

    volume = f"factory-gate-{uuid.uuid4().hex[:12]}"
    subprocess.run(["docker", "volume", "create", volume], check=True, capture_output=True)
    try:
        instance = N8n(volume, fixtures)
        imported = instance.run("import:credentials", "--input=/fixtures/credentials.json")
        assert imported.returncode == 0, imported.stdout + imported.stderr
        imported = instance.run("import:workflow", "--separate", "--input=/workflows")
        assert imported.returncode == 0, imported.stdout + imported.stderr
        yield instance
    finally:
        subprocess.run(["docker", "volume", "rm", "-f", volume], capture_output=True)


def issue(number: int, label: str, author: str = OWNER, **extra: Any) -> dict[str, Any]:
    return {"number": number, "labels": [label], "author": author, **extra}
