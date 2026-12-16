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
# From n8n's own registry, not Docker Hub: the same image, and one registry fewer to fail (D063).
N8N_IMAGE = "docker.n8n.io/n8nio/n8n:2.46.4"
OWNER = "BardieJoensen"
GITHUB_CREDENTIAL = {"id": "factoryGithub001", "name": "GitHub (factory)"}
OLLAMA_CREDENTIALS = [
    {"id": "factoryOllama001", "name": "Ollama (server)"},
    {"id": "factoryOllama002", "name": "Ollama (laptop)"},
]
# The one string the gate changes in its copy of a workflow: an HTTP Request node
# names GitHub's address itself, where the GitHub node takes it from the credential.
GITHUB_API = "https://api.github.com"
# The runner's address in a workflow. The gate's copy names the test runner's port instead.
RUNNER_URL = "http://host.docker.internal:8377"
RUNNER_CREDENTIAL = {"id": "factoryRunner001", "name": "Runner (factory)"}
PRIMARY_MODEL = "gemma4:26b"
FALLBACK_MODEL = "llama3.1:8b"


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


class Writes:
    """What the factory wrote to GitHub, in order, as the fake recorded it."""

    def __init__(self, log: list[dict[str, Any]]) -> None:
        self.log = log

    def label_history(self, number: int) -> list[list[str]]:
        """Every label list the factory set on the issue, in order."""
        return [e["labels"] for e in self.log if e["issue"] == number and e["action"] == "labels"]

    def comments(self, number: int) -> list[str]:
        return [e["body"] for e in self.log if e["issue"] == number and e["action"] == "comment"]

    def actions(self, number: int) -> list[str]:
        """Every kind of write the factory made to the issue, in order."""
        return [e["action"] for e in self.log if e["issue"] == number]

    def pulls(self, number: int) -> list[dict[str, Any]]:
        """Every pull request the factory opened for the issue's branch."""
        return [e for e in self.log if e["issue"] == number and e["action"] == "pull"]

    def states(self, number: int) -> list[str]:
        """Every open or closed state the factory set on the issue, in order."""
        return [e["state"] for e in self.log if e["issue"] == number and e["action"] == "state"]


class FakeGitHub:
    def __init__(self, port: int) -> None:
        self.url = f"http://127.0.0.1:{port}"

    def seed(
        self,
        issues: list[dict[str, Any]],
        comments: dict[int, list] | None = None,
        pulls: list[dict[str, Any]] | None = None,
    ) -> None:
        body = {
            "token_user": OWNER,
            "issues": issues,
            "comments": comments or {},
            "pulls": pulls or [],
        }
        httpx.post(f"{self.url}/_seed", json=body, timeout=5).raise_for_status()

    def state(self) -> dict[str, Any]:
        return httpx.get(f"{self.url}/_state", timeout=5).json()

    def writes(self) -> Writes:
        return Writes(self.state()["log"])

    def developer_comments(self, number: int, body: str) -> None:
        payload = {"number": number, "body": body, "author": OWNER}
        httpx.post(f"{self.url}/_comment", json=payload, timeout=5).raise_for_status()

    def developer_labels(self, number: int, *labels: str) -> None:
        payload = {"number": number, "labels": list(labels)}
        httpx.post(f"{self.url}/_labels", json=payload, timeout=5).raise_for_status()

    def label_history(self, number: int) -> list[list[str]]:
        return self.writes().label_history(number)

    def comments(self, number: int) -> list[str]:
        return self.writes().comments(number)

    def actions(self, number: int) -> list[str]:
        return self.writes().actions(number)


class FakeOllama:
    def __init__(self, port: int) -> None:
        self.url = f"http://127.0.0.1:{port}"

    def seed(self, *rules: dict[str, Any]) -> None:
        """Rules from `answer()`. The first one that matches a request decides the reply."""
        httpx.post(f"{self.url}/_seed", json={"rules": list(rules)}, timeout=5).raise_for_status()

    def requests(self) -> list[dict[str, Any]]:
        """Every chat request the factory sent, in order."""
        return httpx.get(f"{self.url}/_state", timeout=5).json()["log"]


def _fake(module: str) -> tuple[subprocess.Popen, str]:
    port = free_port()
    process = subprocess.Popen(
        [sys.executable, "-m", module, "--port", str(port)],
        cwd=REPO,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        wait_for(f"{url}/_health", process=process)
    except RuntimeError:
        process.terminate()
        raise
    return process, url


@pytest.fixture(scope="session")
def github() -> Iterator[FakeGitHub]:
    process, url = _fake("tests.fakes.fake_github")
    try:
        yield FakeGitHub(int(url.rsplit(":", 1)[1]))
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.fixture(scope="session")
def ollama() -> Iterator[FakeOllama]:
    process, url = _fake("tests.fakes.fake_ollama")
    try:
        yield FakeOllama(int(url.rsplit(":", 1)[1]))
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
def runner_port() -> int:
    return free_port()


@pytest.fixture(scope="session")
def runner(runner_port: int, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Any]:
    """The real runner with the fake agent, pushing to a local bare repository."""
    # Imported here: tests.runner.conftest imports this module.
    from tests.runner.conftest import Runner, make_remote

    base = tmp_path_factory.mktemp("loop-runner")
    instance = Runner(base, make_remote(base), {})
    instance.start(RUNNER_PORT=str(runner_port))
    try:
        yield instance
    finally:
        instance.stop()
        instance.remove_docker_objects()


@pytest.fixture(scope="session")
def n8n(
    github: FakeGitHub,
    ollama: FakeOllama,
    runner: Any,
    runner_port: int,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[N8n]:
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
    credentials += [
        {**credential, "type": "ollamaApi", "data": {"baseUrl": ollama.url}}
        for credential in OLLAMA_CREDENTIALS
    ]
    credentials.append(
        {
            **RUNNER_CREDENTIAL,
            "type": "httpHeaderAuth",
            "data": {"name": "Authorization", "value": f"Bearer {runner.secret}"},
        }
    )
    (fixtures / "credentials.json").write_text(json.dumps(credentials))
    # The gate runs the repository's workflow files with one change: GitHub's
    # address becomes the fake's. The lint allows no other address in a workflow.
    copies = fixtures / "workflows"
    copies.mkdir()
    for workflow in workflows:
        text = workflow.read_text().replace(GITHUB_API, github.url)
        text = text.replace(RUNNER_URL, f"http://127.0.0.1:{runner_port}")
        (copies / workflow.name).write_text(text)
    # The container's user is not the user running the tests (in CI the ids differ).
    for path in (fixtures, copies):
        path.chmod(0o755)
    for path in (fixtures / "credentials.json", *copies.iterdir()):
        path.chmod(0o644)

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
        imported = instance.run("import:workflow", "--separate", "--input=/fixtures/workflows")
        assert imported.returncode == 0, imported.stdout + imported.stderr
        yield instance
    finally:
        subprocess.run(["docker", "volume", "rm", "-f", volume], capture_output=True)


def issue(number: int, label: str, author: str = OWNER, **extra: Any) -> dict[str, Any]:
    return {"number": number, "labels": [label], "author": author, **extra}


def pull(number: int, head: str, author: str = OWNER, **extra: Any) -> dict[str, Any]:
    """A pull request for the fake GitHub. `merged=True` makes it merged and closed."""
    return {"number": number, "head": head, "author": author, **extra}


def comment(body: str, author: str | None = OWNER) -> dict[str, str | None]:
    return {"body": body, "author": author}


def answer(reply: Any, model: str | None = None, text: str | None = None) -> dict[str, Any]:
    """A rule for the fake model: what to reply, for which model and which user message.

    `reply` is a dict (sent as JSON), a string (sent as it is) or an HTTP status to fail with.
    """
    if isinstance(reply, int):
        return {"model": model, "text": text, "status": reply, "content": ""}
    content = reply if isinstance(reply, str) else json.dumps(reply)
    return {"model": model, "text": text, "status": 200, "content": content}
