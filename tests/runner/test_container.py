"""Tier 2, container mode (S07): the agent and the runner's checks run in a Docker container.

The container reaches the model's API through a proxy and nothing else, holds no token but the
model's, is not root, and sees only the task's checkout. The fake agent runs in the same container
and path as the real one; the tests start small TCP servers on the host's bridge address and give
the proxy an allowlist of their own.

Every assertion has a message of its own: the gate self-test looks for it in the output.
"""

import json
import os
import shutil
import socket
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from factory.runner import agent, container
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


# The values no file in the container's mounts may hold, and the runner holds.
WATCHED = {
    "the GitHub token": SECRETS["RUNNER_GITHUB_TOKEN"],
    "the runner's secret": "test-runner-secret",
}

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
        "RUNNER_CHECK_TIERS": "1,2",  # the container's default is 1; this gate's tier 2 is small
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
        "fake-agent-direct: 1.1.1.1:443",
        "fake-agent-resolve: example.com",
        f"fake-agent-walk: {runner.home / 'work'}",
        f"fake-agent-walk: {runner.home / 'git'}",
        f"fake-agent-walk: {runner.home / 'claude-config'}",
        f"fake-agent-walk: {FAKE_AGENT}",
        *(f"fake-agent-find: {value}" for value in WATCHED.values()),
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
    proxy = f"http://{container.proxy_name(runner.home)}:{container.PROXY_PORT}"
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
    assert argv[argv.index("--network") + 1] == container.network_name(config.home), (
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
    checks_mounts = [a for i, a in enumerate(checks) if checks[i - 1] == "--mount"]
    assert not any(str(claude) in mount for mount in checks_mounts), (
        f"the checks' container mounts the agent's config directory: {checks_mounts}"
    )
    assert "CLAUDE_CONFIG_DIR" not in " ".join(checks), (
        "the checks' container is told where the agent's config directory is"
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


def docker_names(kind: str, prefix: str) -> list[str]:
    """The names of Docker's containers (`ps`) or networks (`network`) that start with `prefix`."""
    if kind == "ps":
        command = ["docker", "ps", "-a", "--format", "{{.Names}}"]
    else:
        command = ["docker", "network", "ls", "--format", "{{.Name}}"]
    listed = subprocess.run(command, capture_output=True, text=True).stdout.split()
    return [name for name in listed if name.startswith(prefix)]


def clobbering_config(runner: Runner, allow: str) -> Config:
    """A config for the runner's own home, but with another allowlist."""
    env = {"FACTORY_OWNER": "o", "RUNNER_SECRET": "s", "RUNNER_REMOTE": "r"}
    env.update(RUNNER_HOME=str(runner.home), RUNNER_AGENT_MODE="container", HOME=str(Path.home()))
    return Config.from_env({**env, "RUNNER_PROXY_ALLOW": allow})


def test_each_runner_home_has_its_own_proxy_network_and_container_names(
    start_runner: StartRunner, settings: dict[str, str]
) -> None:
    first = start_runner(**settings)
    second = start_runner("second", **settings)

    assert first.home != second.home, "the test's own premise: two runner homes"
    assert container.proxy_name(first.home) != container.proxy_name(second.home), (
        "two runner homes share one proxy name"
    )
    assert container.network_name(first.home) != container.network_name(second.home), (
        "two runner homes share one network name"
    )
    assert container.run_name(first.home, 1, "agent") != container.run_name(
        second.home, 1, "agent"
    ), "two runner homes share the names of their run containers"
    assert container.proxy_name(first.home) == container.proxy_name(first.home), (
        "one runner home gets a different proxy name each time"
    )
    proxies = docker_names("ps", "factory-agent-proxy")
    assert container.proxy_name(first.home) in proxies, "the first runner's proxy does not run"
    assert container.proxy_name(second.home) in proxies, "the second runner's proxy does not run"
    networks = docker_names("network", "factory-agents")
    assert container.network_name(first.home) in networks, "the first runner has no network"
    assert container.network_name(second.home) in networks, "the second runner has no network"


def test_a_changed_proxy_is_set_right_before_the_next_run_without_a_restart(
    start_runner: StartRunner, settings: dict[str, str], host: Host
) -> None:
    runner = start_runner(**settings)
    # Someone starts a proxy for this home with another allowlist, as a test or a self-test did.
    container.ensure_proxy(clobbering_config(runner, host.denied))

    seen = probe(runner, 70, host)

    allowed = seen["tunnels"][host.allowed]
    assert allowed.startswith("HTTP/1.1 200"), (
        f"a proxy that was changed under the runner was used for the next run: {allowed}"
    )


def test_the_agents_network_is_internal_and_has_no_gateway_and_no_dns(
    start_runner: StartRunner, settings: dict[str, str], host: Host
) -> None:
    runner = start_runner(**settings)
    shown = '{{.Internal}} {{index .Options "com.docker.network.bridge.gateway_mode_ipv4"}}'
    found = subprocess.run(
        ["docker", "network", "inspect", "--format", shown, container.network_name(runner.home)],
        capture_output=True,
        text=True,
    )
    assert found.stdout.split() == ["true", "isolated"], (
        f"the agents' network is not internal and isolated: {found.stdout} {found.stderr}"
    )

    seen = probe(runner, 71, host)
    assert seen["direct"]["1.1.1.1:443"].startswith("failed"), (
        f"the agent's container reached a public address: {seen['direct']['1.1.1.1:443']}"
    )
    assert seen["resolved"]["example.com"].startswith("failed"), (
        f"the agent's container resolved an outside name: {seen['resolved']['example.com']}"
    )


def test_a_network_that_is_not_internal_is_refused(tmp_path: Path) -> None:
    config = clobbering_config(Runner(tmp_path, tmp_path, {}), "a.test:443")
    name = container.network_name(config.home)
    subprocess.run(["docker", "network", "create", name], capture_output=True, check=True)
    try:
        with pytest.raises(container.DockerError, match="not internal"):
            container.ensure_network(config)
    finally:
        subprocess.run(["docker", "network", "rm", name], capture_output=True)


def test_nothing_in_the_containers_mounts_holds_the_github_token_or_the_runners_secret(
    start_runner: StartRunner, settings: dict[str, str], host: Host
) -> None:
    runner = start_runner(**settings)
    seen = probe(runner, 72, host)

    assert seen["found"] == {}, f"a file in the container's mounts holds a secret: {seen['found']}"


def test_the_agents_config_directory_is_empty_at_every_run_and_not_in_the_checks(
    start_runner: StartRunner, settings: dict[str, str]
) -> None:
    runner = start_runner(**settings)
    wrote = runner.run_task(73, "config-write", seconds=60)
    assert wrote["status"] == "done", f"the config-writing run did not end done: {wrote}"
    assert (runner.home / "claude-config").is_dir(), "the agent's config directory is gone"

    read = runner.run_task(74, "config-read", seconds=60)

    assert read["status"] == "done", f"the config-reading run did not end done: {read}"
    seen = json.loads((runner.home / "work/lab/config-seen.json").read_text())
    assert seen == [], f"the container agent found what an earlier run left in its config: {seen}"
    gate_env = json.loads((runner.home / "work/gate-env.json").read_text())
    assert "CLAUDE_CONFIG_DIR" not in gate_env, (
        "the checks' container is told where the agent's config directory is"
    )


def test_a_container_whose_kill_fails_is_still_removed_and_the_run_ends(
    start_runner: StartRunner, settings: dict[str, str], tmp_path: Path
) -> None:
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "docker").write_text(
        f'#!/bin/sh\n[ "$1" = kill ] && exit 1\nexec {shutil.which("docker")} "$@"\n'
    )
    (shim / "docker").chmod(0o755)
    runner = start_runner(RUNNER_TIME_LIMIT="3", PATH=f"{shim}:{os.environ['PATH']}", **settings)

    run = runner.run_task(75, "deaf", seconds=30)

    assert run["status"] == "stuck", f"an agent whose kill failed did not end stuck: {run}"
    assert wait_until(lambda: run_containers(runner) == [], 10), (
        f"a container whose kill failed is left running: {run_containers(runner)}"
    )


def test_a_kill_that_raises_does_not_skip_the_removal_or_the_process_group(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name = f"factory-test-kill-{os.getpid()}"
    subprocess.run(
        ["docker", "run", "-d", "--rm", "--init", "--name", name, container.IMAGE]
        + ["sleep", "600"],
        capture_output=True,
        check=True,
    )
    client = subprocess.Popen(["sleep", "600"], start_new_session=True)

    def failing_kill(name: str) -> None:
        raise container.DockerError("docker kill failed: timed out")

    monkeypatch.setattr(container, "kill", failing_kill)
    try:
        agent.stop_run(client, name)
        listed = subprocess.run(
            ["docker", "ps", "-aq", "--filter", f"name=^{name}$"], capture_output=True, text=True
        )
        assert listed.stdout.split() == [], "a failed kill left the container behind"
        assert client.poll() is not None, "a failed kill left the process group running"
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
        client.kill()
        client.wait()


def test_the_container_default_is_tier_1_and_tier_1_is_always_run() -> None:
    base = {"FACTORY_OWNER": "o", "RUNNER_SECRET": "s", "RUNNER_REMOTE": "r"}
    host_default = Config.from_env(base).check_tiers
    box_default = Config.from_env({**base, "RUNNER_AGENT_MODE": "container"}).check_tiers
    assert host_default == ("1", "2"), f"the host mode does not run both tiers: {host_default}"
    assert box_default == ("1",), f"the container mode does not default to tier 1: {box_default}"
    chosen = Config.from_env(
        {**base, "RUNNER_AGENT_MODE": "container", "RUNNER_CHECK_TIERS": "1,2"}
    )
    assert chosen.check_tiers == ("1", "2"), "both tiers cannot be chosen in the container mode"
    for tiers in ("2", "2,2"):
        with pytest.raises(ConfigError, match="tier 1"):
            Config.from_env({**base, "RUNNER_CHECK_TIERS": tiers})


def test_an_agent_mount_must_be_an_existing_regular_file_outside_the_system_paths(
    tmp_path: Path,
) -> None:
    base = {"FACTORY_OWNER": "o", "RUNNER_SECRET": "s", "RUNNER_REMOTE": "r"}
    fine = tmp_path / "fine.py"
    fine.write_text("x = 1\n")
    sock_path = tmp_path / "some.sock"
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(sock_path))
    (tmp_path / "link").symlink_to("/proc/version")
    try:
        accepted = Config.from_env({**base, "RUNNER_AGENT_MOUNTS": str(fine)})
        assert accepted.agent_mounts == (str(fine),), "a regular file is not accepted as a mount"
        refused = {
            "a directory": str(tmp_path),
            "a socket": str(sock_path),
            "a missing file": str(tmp_path / "missing"),
            "a relative path": "fine.py",
            "a file under /proc": "/proc/version",
            "a link to a file under /proc": str(tmp_path / "link"),
            "the Docker socket": "/var/run/docker.sock",
        }
        taken = []
        for what, path in refused.items():
            try:
                Config.from_env({**base, "RUNNER_AGENT_MOUNTS": f"{fine},{path}"})
                taken.append(what)
            except ConfigError as problem:
                assert "RUNNER_AGENT_MOUNTS" in str(problem), f"the refusal of {what} is unnamed"
        assert taken == [], f"RUNNER_AGENT_MOUNTS accepted: {taken}"
    finally:
        server.close()


def test_docker_gets_the_clients_few_variables_and_none_of_the_runners_secrets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "docker").write_text(f'#!/bin/sh\nenv > "{tmp_path}/seen.env"\n')
    (shim / "docker").chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim}:{os.environ['PATH']}")
    monkeypatch.setenv("RUNNER_SECRET", "value-of-runner-secret")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", TOKEN)
    monkeypatch.setenv("DOCKER_HOST", "unix:///nowhere.sock")

    container.docker("ps")

    seen = dict(line.split("=", 1) for line in (tmp_path / "seen.env").read_text().splitlines())
    assert "RUNNER_SECRET" not in seen, "docker's client was given the runner's secret"
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in seen, "docker's client was given the model token"
    assert seen["DOCKER_HOST"] == "unix:///nowhere.sock", "docker's client lost DOCKER_HOST"
    assert "PATH" in seen and "HOME" in seen, "docker's client lost PATH or HOME"


def test_the_image_has_the_python_the_project_pins() -> None:
    """Found by the first live task in container mode (2026-12-16): the image had Python 3.12,
    the project pins 3.13 in `.python-version`, and the closed network (rightly) lets uv download
    nothing, so `uv run` could not start and the agent ended stuck."""
    repo = Path(__file__).resolve().parents[2]
    pinned = (repo / ".python-version").read_text().strip()
    code = "import sys; print('.'.join(map(str, sys.version_info[:2])))"
    have = container.docker("run", "--rm", container.IMAGE, "python3", "-c", code).stdout.strip()
    assert have == pinned, f"the image has Python {have}, the project pins {pinned}"
