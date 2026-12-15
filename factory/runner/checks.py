"""The runner's own checks of the agent's work, and the flags on what the agent changed.

The agent says `done`; the runner does not take its word for it. It runs the repository's
own gate in the clone and looks at which files the branch changed.
"""

import contextlib
import os
import signal
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from factory.runner import container
from factory.runner.agent import agent_environment, stop_run
from factory.runner.config import Config

OUTPUT_LIMIT = 4000  # characters of the output kept in the run record
LOG_TAIL = 64 * 1024  # bytes read back from the log: a gate may print far more


@dataclass(frozen=True)
class Checks:
    passed: bool
    output: str  # the end of what the gate printed, secrets masked
    failure: str | None = None  # why the checks failed, for the run's reason


def checks_environment(config: Config) -> dict[str, str]:
    """The agent's environment without its model token: the checks need no model."""
    env = agent_environment(config)
    env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
    return env


def run_checks(
    config: Config,
    run_id: int,
    mask: Callable[[str], str],
    started: Callable[[int], None] = lambda pid: None,
) -> Checks:
    """Run `scripts/gate.sh 1`, then `scripts/gate.sh 2`, in the clone. Stop at the first failure.

    What the gate prints goes to a log file of the run, and its last 4000 characters,
    masked, into the run's record.
    """
    gate = config.work / "scripts" / "gate.sh"
    log = config.logs / f"run-{run_id}.checks"
    log.write_bytes(b"")
    failure = None
    if not gate.is_file():
        failure = "the repository has no gate (scripts/gate.sh)"
    else:
        for tier in config.check_tiers:  # never 3: it needs Docker
            failure = run_gate(config, run_id, gate, tier, log, started)
            if failure:
                break
    # Masked before it is cut, so a secret cut in half is not left readable.
    with log.open("rb") as written:
        written.seek(max(0, log.stat().st_size - LOG_TAIL))
        tail = written.read().decode("utf-8", errors="replace")
    output = mask(tail)[-OUTPUT_LIMIT:]
    if failure:
        return Checks(False, output, f"the runner's checks failed: {failure}")
    return Checks(True, output)


def run_gate(
    config: Config,
    run_id: int,
    gate: Path,
    tier: str,
    log: Path,
    started: Callable[[int], None],
) -> str | None:
    """One tier of the gate. Returns why it failed, or None. Its output is appended to `log`.

    `started` gets the gate's pid, stored like the agent's: a runner that dies during the
    checks leaves the gate running in its own session, and the next start stops it.
    """
    argv, env, name = [str(gate), tier], checks_environment(config), None
    if config.container:
        name = container.run_name(config.home, run_id, f"checks-{tier}")
        argv, env = container.wrap(config, name, argv, agent=False, stdin=False)
    with log.open("ab") as out:
        out.write(f"== scripts/gate.sh {tier}\n".encode())
        out.flush()
        try:
            process = subprocess.Popen(
                argv,
                cwd=config.work,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,  # one stream, in the order it was written
                start_new_session=True,  # its own process group, so the limit stops all of it
            )
        except OSError as problem:
            return f"tier {tier} could not be started: {problem}"
        try:
            started(process.pid)
            process.wait(timeout=config.check_limit)
        except subprocess.TimeoutExpired:
            stop_run(process, name)
            return f"tier {tier} was stopped at the time limit of {config.check_limit} s"
        except BaseException:
            stop_run(process, name)
            raise
        # The gate has ended. Anything it left running in its group goes too.
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
    if process.returncode != 0:
        return f"tier {tier} exited with exit code {process.returncode}"
    return None


def is_test_file(path: str) -> bool:
    """A path with a `tests` directory, a file named test_*.py or *_test.py, or conftest.py."""
    *directories, name = path.split("/")
    if "tests" in directories or name == "conftest.py":
        return True
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


# What decides what the checks run and install. The runner runs the branch's own gate,
# so an agent that rewrote it (to `exit 0`, say) would pass. Flagged, not refused: a
# task on the factory itself may change the gate for good reasons. File names count at
# any depth and whether the file is new or not: a new conftest.py can skip every test.
CHECK_CONFIG = {
    "pyproject.toml",
    "uv.lock",
    "conftest.py",
    "pytest.ini",
    "tox.ini",
    "setup.cfg",
    "ruff.toml",
    ".ruff.toml",
    "sitecustomize.py",
    "usercustomize.py",
}


def flags_for(changes: Iterable[tuple[str, str]]) -> list[str]:
    """What a person should look at. `changes` are (status, path) pairs: A, M, D or T.

    A new test file (A) is fine. A test that already existed on main (M, D, T) is not
    for the agent to change, and neither is anything under .github/, the scripts the
    checks run, or the project's dependencies.
    """
    flags = []
    for status, path in changes:
        if path.startswith(".github/"):
            flags.append(f"changes {path}")
        elif path.startswith("scripts/") or path.rsplit("/", 1)[-1] in CHECK_CONFIG:
            flags.append(f"changes {path}, which the runner's checks depend on")
        elif is_test_file(path) and status != "A":
            flags.append(f"changes the existing test {path}")
    return flags
