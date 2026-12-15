"""The runner's settings. Read once from the environment when the runner starts."""

import os
import shlex
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

# The only variables a child process (git, the agent) inherits from the runner.
# Everything else, the runner's secret and tokens above all, stays behind.
INHERITED = ["PATH", "HOME", "LANG", "LC_ALL", "TERM", "TMPDIR"]
REQUIRED = ["FACTORY_OWNER", "RUNNER_SECRET", "RUNNER_REMOTE"]
MODES = ["host", "container"]
# A file that is mounted into the agent's container must not come from these: they are the
# host's own control surface (sockets, process and device files), whatever the file is.
FORBIDDEN_MOUNTS = ("/run", "/var/run", "/proc", "/sys", "/dev")
# What the agent's container may reach: the model's API and the Python package index.
DEFAULT_PROXY_ALLOW = "api.anthropic.com:443,pypi.org:443,files.pythonhosted.org:443"


class ConfigError(Exception):
    """A setting is missing or wrong. The message says which."""


def allowed_environment(environ: Mapping[str, str]) -> dict[str, str]:
    return {name: environ[name] for name in INHERITED if name in environ}


def _number(environ: Mapping[str, str], name: str, default: int) -> int:
    text = environ.get(name, str(default))
    if not text.isdigit() or int(text) < 1:
        raise ConfigError(f"{name} must be a whole number above 0, not {text!r}")
    return int(text)


def default_tiers(mode: str) -> str:
    return "1" if mode == "container" else "1,2"


def check_mount(path: str) -> None:
    """Refuse an agent mount that is not an existing regular file outside the host's own paths."""
    real = os.path.realpath(path)  # a link is judged by where it ends
    if not os.path.isabs(path) or not os.path.isfile(real):
        raise ConfigError(f"RUNNER_AGENT_MOUNTS may name only existing regular files: {path!r}")
    for forbidden in FORBIDDEN_MOUNTS:
        if real == forbidden or real.startswith(forbidden + "/"):
            raise ConfigError(
                f"RUNNER_AGENT_MOUNTS may not name a file under {forbidden}: {path!r}"
            )


@dataclass(frozen=True)
class Config:
    owner: str  # the GitHub login whose tasks and comments count
    secret: str  # shared with n8n; every route but /health needs it
    remote: str  # a git URL, or a path to a bare repository in tests
    home: Path  # work/, runner.sqlite, logs/ and claude-config/ live here
    time_limit: int  # seconds an agent may run
    agent_bin: list[str]
    agent_model: str
    github_token: str | None  # for git fetch and push over https, nothing else
    oauth_token: str | None  # for the agent, nothing else
    child_environment: dict[str, str]  # what a child process inherits
    host: str
    port: int
    git_timeout: int = 120  # seconds any one git command may take; a stalled fetch ends here
    check_limit: int = 900  # seconds each of the runner's checks (one gate tier) may take
    agent_mode: str = "host"  # host: a process of the developer's user. container: S07
    proxy_allow: str = DEFAULT_PROXY_ALLOW  # host:port the container's proxy tunnels to
    agent_memory: str = "4g"  # memory limit of each container
    agent_mounts: tuple[str, ...] = ()  # extra host paths, read-only at the same path
    check_tiers: tuple[str, ...] = ("1", "2")  # which tiers of the gate the runner runs

    @property
    def container(self) -> bool:
        return self.agent_mode == "container"

    @property
    def work(self) -> Path:
        return self.home / "work"

    @property
    def git_dir(self) -> Path:
        """The clone's git directory, kept outside the agent's checkout."""
        return self.home / "git"

    @property
    def agent_home(self) -> Path:
        """The agent's HOME: not the developer's, so ~/.config and ~/.ssh are not at hand."""
        return self.home / "agent-home"

    @property
    def logs(self) -> Path:
        return self.home / "logs"

    @property
    def claude_config(self) -> Path:
        return self.home / "claude-config"

    @property
    def database(self) -> Path:
        return self.home / "runner.sqlite"

    @staticmethod
    def from_env(environ: Mapping[str, str] = os.environ) -> "Config":
        missing = [name for name in REQUIRED if not environ.get(name)]
        if missing:
            raise ConfigError("missing environment variable: " + ", ".join(missing))
        mode = environ.get("RUNNER_AGENT_MODE") or "host"
        if mode not in MODES:
            raise ConfigError(f"RUNNER_AGENT_MODE must be one of {', '.join(MODES)}, not {mode!r}")
        # The container has no Docker, so the real gate's tier 2 cannot run in it: tier 1 only.
        tiers = tuple((environ.get("RUNNER_CHECK_TIERS") or default_tiers(mode)).split(","))
        if not set(tiers) <= {"1", "2"} or "1" not in tiers:
            raise ConfigError(
                f"RUNNER_CHECK_TIERS must list tier 1, and 2 if wanted, not {tiers!r}"
            )
        mounts = tuple(m for m in (environ.get("RUNNER_AGENT_MOUNTS") or "").split(",") if m)
        for mount in mounts:
            check_mount(mount)
        default_home = Path.home() / ".local/share/software-factory/runner"
        return Config(
            owner=environ["FACTORY_OWNER"],
            secret=environ["RUNNER_SECRET"],
            remote=environ["RUNNER_REMOTE"],
            home=Path(environ.get("RUNNER_HOME") or default_home).expanduser(),
            time_limit=_number(environ, "RUNNER_TIME_LIMIT", 1800),
            agent_bin=shlex.split(environ.get("RUNNER_AGENT_BIN") or "claude"),
            agent_model=environ.get("RUNNER_AGENT_MODEL") or "sonnet",
            github_token=environ.get("RUNNER_GITHUB_TOKEN") or None,
            oauth_token=environ.get("CLAUDE_CODE_OAUTH_TOKEN") or None,
            child_environment=allowed_environment(environ),
            host=environ.get("RUNNER_HOST", "127.0.0.1"),
            port=_number(environ, "RUNNER_PORT", 8377),
            check_limit=_number(environ, "RUNNER_CHECK_LIMIT", 900),
            agent_mode=mode,
            proxy_allow=environ.get("RUNNER_PROXY_ALLOW") or DEFAULT_PROXY_ALLOW,
            agent_memory=environ.get("RUNNER_AGENT_MEMORY") or "4g",
            agent_mounts=mounts,
            check_tiers=tiers,
        )
