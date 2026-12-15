"""Tier 2, container mode (S07): the agent and the runner's checks run in a Docker container.

The container reaches the model's API through a proxy and nothing else, holds no token but the
model's, is not root, and sees only the task's checkout. The fake agent runs in the same container
and path as the real one; the tests start small TCP servers on the host's bridge address and give
the proxy an allowlist of their own.

Every assertion has a message of its own: the gate self-test looks for it in the output.
"""

import json
import os
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from factory.runner import container
from factory.runner.config import Config, ConfigError
from tests.runner.conftest import FAKE_AGENT, Runner, has_branch, make_remote

StartRunner = Callable[..., Runner]

TOKEN = "value-of-oauth-token"
SECRETS = {
    "RUNNER_SECRET": "value-of-runner-secret",
    "RUNNER_GITHUB_TOKEN": "value-of-github-token",
    "GITHUB_TOKEN": "value-of-github-token-two",
    "GH_TOKEN": "value-of-gh-token",
}

# The seeded repository's gate for the container, which holds no pytest: tier 1 runs every
# lab/test_*.py function by hand and prints what pytest would ("1 passed").
CONTAINER_GATE = """#!/bin/sh
case "$1" in
  1) python3 - <<'PY'
import glob, runpy
count = 0
for path in sorted(glob.glob("lab/test_*.py")):
    for name, test in runpy.run_path(path).items():
        if name.startswith("test_"):
            test()
            count += 1
print(f"{count} passed")
PY
     ;;
  2) if [ -e lab/fail-tier-2 ]; then echo "tier 2 refused the change"; exit 1; fi
     exec python3 -c "import json, os; json.dump(dict(os.environ), open('gate-env.json','w'))" ;;
  *) echo "usage: scripts/gate.sh [1|2|3]" >&2; exit 2 ;;
esac
"""


@pytest.fixture(scope="module", autouse=True)
def image() -> None:
    """Build the agent's image once, so no test waits for it."""
    container.ensure_image()


@pytest.fixture
def remote(tmp_path: Path) -> Path:
    return make_remote(tmp_path, CONTAINER_GATE)


SERVER = """
import socketserver, sys
text = sys.argv[1].encode()

class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.sendall(text)

server = socketserver.ThreadingTCPServer(("0.0.0.0", 9000), Handler)
print("ready", flush=True)
server.serve_forever()
"""


class Host:
    """Two small TCP servers, each in a container on Docker's default network.

    The host's own bridge address cannot be used: the host's firewall drops what containers send
    to it. The proxy reaches these two the way it reaches the model's API, over the bridge.
    """

    def __init__(self) -> None:
        self.names = [f"factory-test-{word}-{os.getpid()}" for word in ("allowed", "denied")]
        self.allowed, self.denied = (self.serve(n, n.split("-")[2]) for n in self.names)

    def serve(self, name: str, word: str) -> str:
        """Start a server that says `hello from <word>`. Returns its host:port."""
        subprocess.run(
            ["docker", "run", "-d", "--rm", "--init", "--name", name, "--network", "bridge"]
            + ["--user", f"{os.getuid()}:{os.getgid()}", "--cap-drop", "ALL", "--read-only"]
            + [container.IMAGE, "python3", "-c", SERVER, f"hello from {word}"],
            capture_output=True,
            check=True,
        )
        assert wait_until(lambda: "ready" in logs(name), 15), (
            f"the test server {name} did not start"
        )
        shown = "{{.NetworkSettings.Networks.bridge.IPAddress}}"
        found = subprocess.run(
            ["docker", "inspect", "--format", shown, name],
            capture_output=True,
            text=True,
            check=True,
        )
        return f"{found.stdout.strip()}:9000"

    def close(self) -> None:
        subprocess.run(["docker", "rm", "-f", *self.names], capture_output=True)


def logs(name: str) -> str:
    return subprocess.run(["docker", "logs", name], capture_output=True, text=True).stdout


@pytest.fixture(scope="module")
def host() -> Iterator[Host]:
    host = Host()
    yield host
    host.close()


@pytest.fixture
def settings(host: Host) -> dict[str, str]:
    """The runner's container settings: the fake agent mounted in, and a proxy of the test's own."""
    return {
        "RUNNER_AGENT_MODE": "container",
        "RUNNER_AGENT_BIN": f"python3 {FAKE_AGENT}",
        "RUNNER_AGENT_MOUNTS": str(FAKE_AGENT),
        "RUNNER_PROXY_ALLOW": host.allowed,
        "CLAUDE_CODE_OAUTH_TOKEN": TOKEN,
        **SECRETS,
    }


def run_containers(runner: Runner) -> list[str]:
    """The names of this runner's containers that still exist, running or not."""
    label = f"label=software-factory.runner={runner.home}"
    listed = subprocess.run(
        ["docker", "ps", "-a", "--filter", "name=factory-run-", "--filter", label]
        + ["--format", "{{.Names}}"],
        capture_output=True,
        text=True,
    )
    return listed.stdout.split()


def wait_until(condition: Callable[[], bool], seconds: float = 15) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.2)
    return condition()


def probe(runner: Runner, issue: int, host: Host, extra: str = "") -> dict:
    """Run the fake agent's probe in the container and return what it saw."""
    lines = [
        "fake-agent-mode: probe",
        f"fake-agent-list: {Path.home()}",
        "fake-agent-path: /var/run/docker.sock",
        f"fake-agent-tunnel: {host.allowed}",
        f"fake-agent-tunnel: {host.denied}",
        "fake-agent-tunnel: example.com:443",
        f"fake-agent-direct: {host.allowed}",
        f"fake-agent-direct: {host.denied}",
    ]
    run = runner.run_task(issue, "probe", body=task(issue, "\n".join(lines) + "\n" + extra))
    assert run["status"] == "done", f"the probe run did not end done: {run}"
    return json.loads((runner.home / "work/lab/probe.json").read_text())


def task(issue: int, spec: str) -> dict:
    return {"issue": issue, "title": "Probe", "author": "BardieJoensen", "spec": spec}


def test_the_agents_container_reaches_the_model_host_and_no_other(
    start_runner: StartRunner, settings: dict[str, str], host: Host
) -> None:
    runner = start_runner(**settings)
    seen = probe(runner, 60, host)

    allowed = seen["tunnels"][host.allowed]
    assert allowed.startswith("HTTP/1.1 200"), (
        f"the proxy refused a host on its allowlist: {allowed}"
    )
    assert "hello from allowed" in allowed, f"nothing came through the proxy's tunnel: {allowed}"
    denied = seen["tunnels"][host.denied]
    assert denied.startswith("HTTP/1.1 403"), (
        f"the proxy tunnelled to a host outside the allowlist: {denied}"
    )
    assert "hello from denied" not in denied, f"a host outside the allowlist answered: {denied}"
    named = seen["tunnels"]["example.com:443"]
    assert named.startswith("HTTP/1.1 403"), (
        f"the proxy tunnelled to a name outside the allowlist: {named}"
    )
    plain = seen["plain_http"][host.allowed]
    assert plain.startswith("HTTP/1.1 403"), f"the proxy accepted a plain HTTP request: {plain}"
    for target, result in seen["direct"].items():
        assert result.startswith("failed"), (
            f"the agent's container reached {target} round the proxy: {result}"
        )


def test_the_agents_container_holds_nothing_it_should_not(
    start_runner: StartRunner, settings: dict[str, str], host: Host
) -> None:
    assert Path.home().exists(), "the test's own premise: the developer's home exists on the host"
    runner = start_runner(**settings)
    seen = probe(runner, 61, host)

    assert seen["uid"] != 0, "the agent runs as root in its container"
    assert seen["uid"] == os.getuid(), "the agent does not run as the developer's own uid"
    # The fake agent's own file is mounted from under the developer's home, so the path to it
    # exists in the container. Nothing else of the home does: no .ssh, no .config, no .claude.
    on_the_way = (
        [FAKE_AGENT.relative_to(Path.home()).parts[0]]
        if FAKE_AGENT.is_relative_to(Path.home())
        else []
    )
    home = seen["listed"][str(Path.home())]
    assert home in (None, on_the_way), f"the developer's home is visible in the container: {home}"
    assert seen["visible"]["/var/run/docker.sock"] is False, "the Docker socket is in the container"

    environment = seen["environment"]
    assert environment["CLAUDE_CODE_OAUTH_TOKEN"] == TOKEN, "the agent did not get its model token"
    assert environment["HOME"] == "/home/agent", f"the agent's HOME is {environment['HOME']}"
    assert environment["CLAUDE_CONFIG_DIR"] == str(runner.home / "claude-config"), (
        "the agent's config directory is not the mounted one"
    )
    for name, value in SECRETS.items():
        assert name not in environment, f"the container's environment holds {name}"
        assert value not in json.dumps(environment), (
            f"the container's environment holds the value of {name}"
        )
    proxy = f"http://{container.PROXY}:{container.PROXY_PORT}"
    assert environment["HTTPS_PROXY"] == proxy, "the container is not pointed at the proxy"
    assert environment["NO_PROXY"] == "", "the container's NO_PROXY lets a host round the proxy"
    assert environment["DISABLE_TELEMETRY"] == "1", "the container does not switch telemetry off"
    assert environment["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] == "1", (
        "nonessential traffic is on"
    )


def test_the_container_is_started_with_only_the_checkouts_mounted(tmp_path: Path) -> None:
    env = {"FACTORY_OWNER": "o", "RUNNER_SECRET": "s", "RUNNER_REMOTE": "r"}
    env.update(
        RUNNER_HOME=str(tmp_path), CLAUDE_CODE_OAUTH_TOKEN=TOKEN, RUNNER_AGENT_MODE="container"
    )
    env.update(RUNNER_GITHUB_TOKEN="value-of-github-token", HOME=str(Path.home()))
    config = Config.from_env(env)
    argv, client = container.wrap(config, "factory-run-0-agent", ["agent"], agent=True, stdin=True)

    mounts = [a.removeprefix("type=bind,") for i, a in enumerate(argv) if argv[i - 1] == "--mount"]
    work, git_dir, claude = config.work, config.git_dir, config.claude_config
    assert mounts == [
        f"src={work},dst={work}",
        f"src={git_dir},dst={git_dir},readonly",
        f"src={claude},dst={claude}",
    ], f"the container mounts more than the checkout, its git directory and its config: {mounts}"
    assert "-v" not in argv and "--volume" not in argv, "the container is given a volume"
    assert "docker.sock" not in " ".join(argv), "the Docker socket is named on the command line"
    for flag in ("--read-only", "--init", "--rm"):
        assert flag in argv, f"the container is started without {flag}"
    assert argv[argv.index("--cap-drop") + 1] == "ALL", "the container keeps a capability"
    assert "no-new-privileges" in argv, "the container may gain privileges"
    assert argv[argv.index("--network") + 1] == container.NETWORK, (
        "the container is not on the internal network"
    )
    user = argv[argv.index("--user") + 1]
    assert user.split(":")[0] != "0", "the agent's container is started as root"
    assert user == f"{os.getuid()}:{os.getgid()}", "the container's user is not the developer's"
    assert "--memory" in argv and "--pids-limit" in argv, (
        "the container has no memory or process limit"
    )

    assert TOKEN not in argv, "the model token is on the docker command line, where ps shows it"
    assert "CLAUDE_CODE_OAUTH_TOKEN" in argv, "the model token is not passed to the container"
    assert client["CLAUDE_CODE_OAUTH_TOKEN"] == TOKEN, (
        "docker's client does not hold the token to pass on"
    )
    assert "RUNNER_GITHUB_TOKEN" not in client and "RUNNER_SECRET" not in client, (
        "docker's client holds a secret it should not"
    )
    checks, client = container.wrap(
        config, "factory-run-0-checks-1", ["gate"], agent=False, stdin=False
    )
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in checks, "the checks' container gets the model token"
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in client, (
        "the checks' docker client holds the model token"
    )


def test_a_good_task_is_done_in_the_container_and_its_branch_pushed(
    start_runner: StartRunner, settings: dict[str, str], remote: Path
) -> None:
    runner = start_runner(**settings)
    run = runner.run_task(62, "done", seconds=60)

    assert run["status"] == "done", f"the container run did not end done: {run}"
    assert has_branch(remote, "issue-62"), "the container run pushed no branch"
    assert run["checks"]["passed"] is True, f"the checks in the container did not pass: {run}"
    assert "1 passed" in run["checks"]["output"], "the checks' output is not in the run"
    written = runner.home / "work/lab/fake_output.txt"
    assert written.stat().st_uid == os.getuid(), (
        "the agent's file in the checkout is not the developer's"
    )
    seen = json.loads((runner.home / "work/gate-env.json").read_text())
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in seen, "the checks' container got the model token"
    assert seen["HOME"] == "/home/agent", f"the checks' HOME is {seen['HOME']}"
    assert run_containers(runner) == [], "a container is left after a run that ended"


def test_a_question_from_the_container_agent_is_reported(
    start_runner: StartRunner, settings: dict[str, str]
) -> None:
    runner = start_runner(**settings)
    run = runner.run_task(63, "question", seconds=60)
    assert run["status"] == "question", f"the container agent's question was not reported: {run}"
    assert run["question"] == "Which format?", "the question is not the agent's own"


def test_failing_tests_in_the_container_make_the_run_stuck_with_their_output(
    start_runner: StartRunner, settings: dict[str, str], remote: Path
) -> None:
    runner = start_runner(**settings)
    run = runner.run_task(64, "failing-tests", seconds=60)
    assert run["status"] == "stuck", (
        f"failing tests in the container did not make the run stuck: {run}"
    )
    assert "test_fake_failing" in run["checks"]["output"], "the container's test output is not kept"
    assert "fake failing test ***" in run["checks"]["output"], (
        "the token in the container's output is not masked"
    )
    assert has_branch(remote, "issue-64"), "a run whose container checks failed pushed no branch"


@pytest.mark.parametrize("mode", ["hang", "deaf"])
def test_a_container_agent_that_never_ends_is_stopped_and_its_container_removed(
    mode: str, start_runner: StartRunner, settings: dict[str, str]
) -> None:
    runner = start_runner(RUNNER_TIME_LIMIT="3", **settings)
    run = runner.run_task(65, mode, seconds=30)

    assert run["status"] == "stuck", f"a {mode} agent in the container was not stopped: {run}"
    assert "time limit" in run["reason"], f"the reason does not name the time limit: {run}"
    assert wait_until(lambda: run_containers(runner) == [], 10), (
        f"the runner leaves a timed-out agent's container running: {run_containers(runner)}"
    )


def test_a_container_left_by_a_killed_runner_is_removed_at_the_next_start(
    start_runner: StartRunner, settings: dict[str, str]
) -> None:
    runner = start_runner(**settings)
    sent = runner.post(66, "hang")
    assert sent.status_code == 202, f"the task was not accepted: {sent.status_code}"
    assert wait_until(lambda: run_containers(runner) != [], 30), "no container started for the task"

    runner.kill()
    assert run_containers(runner) != [], (
        "the container did not outlive the runner: nothing to clean up"
    )
    runner.start(**settings)
    assert wait_until(lambda: run_containers(runner) == [], 15), (
        "a container left by a killed runner was still there after the next start"
    )
    run = runner.get("/results/66").json()
    assert run["status"] == "stuck", f"the run the killed runner left is not stuck: {run}"


def test_the_container_settings_are_read_and_a_wrong_one_is_refused() -> None:
    base = {"FACTORY_OWNER": "o", "RUNNER_SECRET": "s", "RUNNER_REMOTE": "r"}
    plain = Config.from_env(base)
    assert plain.agent_mode == "host", "the runner does not default to the host mode"
    assert plain.check_tiers == ("1", "2"), "the runner does not default to both tiers"
    assert "api.anthropic.com:443" in plain.proxy_allow, (
        "the model's host is not allowed by default"
    )
    assert "github.com" not in plain.proxy_allow, "GitHub is allowed by default"
    set_up = {
        "RUNNER_AGENT_MODE": "container",
        "RUNNER_CHECK_TIERS": "1",
        "RUNNER_AGENT_MEMORY": "1g",
    }
    config = Config.from_env({**base, **set_up, "RUNNER_PROXY_ALLOW": "a.test:443,b.test:443"})
    assert config.container and config.check_tiers == ("1",), "the container settings are not read"
    assert config.proxy_allow == "a.test:443,b.test:443", "the proxy's allowlist is not a setting"
    with pytest.raises(ConfigError, match="RUNNER_AGENT_MODE"):
        Config.from_env({**base, "RUNNER_AGENT_MODE": "docker"})
    with pytest.raises(ConfigError, match="RUNNER_CHECK_TIERS"):
        Config.from_env({**base, "RUNNER_CHECK_TIERS": "3"})
