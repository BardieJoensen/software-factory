"""The agent's and the checks' container (RUNNER_AGENT_MODE=container).

The image holds Python, uv, git and Claude Code. The container runs as the developer's uid, with
no capabilities and a read-only root, and sees the clone's work tree and its git directory
(read-only); the agent's container also sees the agent's config directory, the checks' does not.
Its network is internal, so it has no route out (and, `isolated`, no gateway address either); the
one way out is the allowlisting proxy in proxy.py, in a container of its own. The proxy, the
network and the run containers are named after the runner home (`home_id`), so two runners, or a
test and the live runner, never share or reconfigure each other's.
"""

import contextlib
import hashlib
import os
import subprocess
from pathlib import Path

from factory.runner.config import Config

IMAGE = "factory-agent"
PROXY_PORT = 3128
LABEL = "software-factory.runner"  # on every run container: the runner home that started it
IMAGE_DIR = Path(__file__).resolve().parent.parent / "agent-image"
PROXY_FILE = Path(__file__).resolve().with_name("proxy.py")
CLIENT_VARIABLES = ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG")
HOME = "/home/agent"  # the container's own home, a tmpfs: never the developer's


class DockerError(Exception):
    pass


def proxy_name(home: Path) -> str:
    return f"factory-agent-proxy-{home_id(home)}"


def network_name(home: Path) -> str:
    return f"factory-agents-{home_id(home)}"


def run_name(home: Path, run_id: int, role: str) -> str:
    """The name of a run's container: `role` is `agent` or `checks-<tier>`."""
    return f"factory-run-{home_id(home)}-{run_id}-{role}"


def home_id(home: Path) -> str:
    return hashlib.sha256(str(home).encode()).hexdigest()[:8]


def docker(*args: str, check: bool = True, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    """One docker command of the runner's own (set-up, clean-up). Never given a secret.

    The client gets only the variables it needs to find the daemon and its own config.
    """
    env = {name: os.environ[name] for name in CLIENT_VARIABLES if name in os.environ}
    try:
        done = subprocess.run(
            ["docker", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as problem:
        raise DockerError(f"docker {args[0]} failed: {problem}") from None
    if check and done.returncode != 0:
        raise DockerError(f"docker {args[0]} failed: {done.stderr.strip()[-300:]}")
    return done


def fingerprint(*parts: bytes | str) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part if isinstance(part, bytes) else part.encode())
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def ensure_image() -> None:
    """Build the image if it is missing or was built from another Dockerfile."""
    wanted = fingerprint((IMAGE_DIR / "Dockerfile").read_bytes())
    label = '{{index .Config.Labels "software-factory.dockerfile"}}'
    have = docker("image", "inspect", "--format", label, IMAGE, check=False)
    if have.returncode == 0 and have.stdout.strip() == wanted:
        return
    docker(
        "build",
        "--label",
        f"software-factory.dockerfile={wanted}",
        "-t",
        IMAGE,
        str(IMAGE_DIR),
        timeout=1800,
    )


def hardening(config: Config) -> list[str]:
    """What every container of ours gets: the developer's uid, no capabilities, nothing writable."""
    uid, gid = os.getuid(), os.getgid()
    tmpfs = f"rw,exec,size=1g,uid={uid},gid={gid}"  # `exec`: Docker's default is noexec
    return [
        "--user", f"{uid}:{gid}",
        "--init",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--pids-limit", "512",
        "--memory", config.agent_memory,
        "--read-only",
        "--tmpfs", "/tmp:rw,exec,size=1g,mode=1777",
        "--tmpfs", f"{HOME}:{tmpfs},mode=0700",
    ]  # fmt: skip


def ensure_network(config: Config) -> None:
    """Create the agents' network, or check that the one there is internal. Refuse if it is not.

    `--internal` gives no route out. `isolated` also gives the bridge no gateway address on the
    host, so a container on it has nothing to send packets to, not even the host.
    """
    name = network_name(config.home)
    have = docker("network", "inspect", "--format", "{{.Internal}}", name, check=False)
    if have.returncode != 0:
        docker(
            "network", "create", "--internal",
            "-o", "com.docker.network.bridge.gateway_mode_ipv4=isolated", name,
        )  # fmt: skip
    elif have.stdout.strip() != "true":
        raise DockerError(f"the network {name} is not internal: remove it and start again")


def ensure_proxy(config: Config) -> None:
    """Start the proxy on the internal and the default network, unless it runs as wanted already."""
    image_id = docker("image", "inspect", "--format", "{{.Id}}", IMAGE).stdout.strip()
    wanted = fingerprint(PROXY_FILE.read_bytes(), config.proxy_allow, image_id)
    name = proxy_name(config.home)
    have = docker(
        "inspect",
        "--format",
        '{{index .Config.Labels "software-factory.proxy"}} {{.State.Running}}',
        name,
        check=False,
    )
    if have.returncode == 0 and have.stdout.split() == [wanted, "true"]:
        return
    docker("rm", "-f", name, check=False)
    docker(
        "run", "-d", "--name", name, "--network", "bridge",
        "--label", f"software-factory.proxy={wanted}",
        *hardening(config),
        "--mount", f"type=bind,src={PROXY_FILE},dst=/proxy.py,readonly",
        "-e", f"RUNNER_PROXY_ALLOW={config.proxy_allow}",
        IMAGE, "python3", "/proxy.py",
    )  # fmt: skip
    docker("network", "connect", network_name(config.home), name)


def ensure_ready(config: Config) -> None:
    """The network and the proxy as wanted. Before every run, not only at the runner's start."""
    ensure_network(config)
    ensure_proxy(config)


def remove_leftovers(config: Config) -> None:
    """Remove the containers a runner with this home left behind when it died."""
    found = docker("ps", "-aq", "--filter", f"label={LABEL}={config.home}").stdout.split()
    if found:
        docker("rm", "-f", *found, check=False)


def prepare(config: Config) -> None:
    """At the runner's start: the image, the internal network, the proxy, and a clean slate."""
    ensure_image()
    ensure_ready(config)
    remove_leftovers(config)


def wrap(
    config: Config, name: str, argv: list[str], *, agent: bool, stdin: bool
) -> tuple[list[str], dict[str, str]]:
    """The `docker run` command that runs `argv` in the image, and the environment for the client.

    `agent` is True for the coding agent, False for the checks: only the agent gets the model
    token, its config directory and the extra mounts. The token is named (`-e NAME`), not given:
    docker takes its value from the client's own environment, so no command line, and no `ps`,
    shows it.
    """
    proxy = f"http://{proxy_name(config.home)}:{PROXY_PORT}"
    variables = {
        "HOME": HOME,
        "NO_PROXY": "",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "DISABLE_TELEMETRY": "1",
        "DISABLE_ERROR_REPORTING": "1",
    }
    for key in ("HTTPS_PROXY", "HTTP_PROXY"):
        variables[key] = variables[key.lower()] = proxy
    for key in ("LANG", "LC_ALL", "TERM"):  # PATH and TMPDIR are the image's, not the host's
        if key in config.child_environment:
            variables[key] = config.child_environment[key]

    def mount(path: Path | str, mode: str = "") -> list[str]:
        return ["--mount", f"type=bind,src={path},dst={path}{mode}"]

    flags = ["run", "--rm", "--name", name, "--label", f"{LABEL}={config.home}"]
    flags += hardening(config) + ["--network", network_name(config.home)]
    flags += ["--workdir", str(config.work)]
    flags += mount(config.work) + mount(config.git_dir, ",readonly")
    if agent:
        variables["CLAUDE_CONFIG_DIR"] = str(config.claude_config)
        flags += mount(config.claude_config)
        for extra in config.agent_mounts:
            flags += mount(extra, ",readonly")
    for key, value in variables.items():
        flags += ["-e", f"{key}={value}"]
    client = dict(config.child_environment)  # the docker client's own: PATH, HOME for its config
    if agent and config.oauth_token:
        flags += ["-e", "CLAUDE_CODE_OAUTH_TOKEN"]
        client["CLAUDE_CODE_OAUTH_TOKEN"] = config.oauth_token
    if stdin:
        flags += ["-i"]
    return ["docker", *flags, IMAGE, *argv], client


def kill(name: str) -> None:
    """Stop a container at once. Killing the `docker run` client alone would leave it running."""
    docker("kill", name, check=False, timeout=30)


def remove(name: str) -> None:
    docker("rm", "-f", name, check=False, timeout=30)


def stop(name: str) -> None:
    """Kill a container, and remove it whether or not the kill worked (it may have timed out)."""
    try:
        with contextlib.suppress(DockerError):
            kill(name)
    finally:  # the removal is the second try
        with contextlib.suppress(DockerError):
            remove(name)
