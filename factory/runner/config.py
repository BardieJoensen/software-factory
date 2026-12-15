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


class ConfigError(Exception):
    """A setting is missing or wrong. The message says which."""


def allowed_environment(environ: Mapping[str, str]) -> dict[str, str]:
    return {name: environ[name] for name in INHERITED if name in environ}


def _number(environ: Mapping[str, str], name: str, default: int) -> int:
    text = environ.get(name, str(default))
    if not text.isdigit() or int(text) < 1:
        raise ConfigError(f"{name} must be a whole number above 0, not {text!r}")
    return int(text)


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
        )
