"""Start the coding agent and turn what it prints into a verdict.

`read_result` is the only function that knows the shape of Claude Code's JSON output.
"""

import contextlib
import json
import os
import shutil
import signal
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from factory.runner import container
from factory.runner.config import Config

SCHEMA = json.loads((Path(__file__).parent / "verdict.schema.json").read_text())
# `--restricted` confines the file tools to the checkout, ignores settings files the
# agent could write there, and refuses edits to git and settings files without a person.
# `--tools` names the tools that exist at all; `--allowedTools` which run without asking.
TOOLS = "Read,Edit,Write,Glob,Grep,Bash"
ALLOWED = "Read,Edit,Write,Glob,Grep,Bash(uv run pytest:*),Bash(uv run ruff:*)"
GRACE_SECONDS = 5  # between SIGTERM and SIGKILL


@dataclass(frozen=True)
class AgentResult:
    verdict: str  # done, question or stuck
    summary: str = ""
    question: str | None = None
    reason: str | None = None
    cost_usd: float | None = None
    turns: int | None = None


def stuck(reason: str, cost: float | None = None, turns: int | None = None) -> AgentResult:
    return AgentResult("stuck", reason=reason, cost_usd=cost, turns=turns)


def schema_error(verdict: dict[str, Any]) -> str | None:
    """The first way `verdict` breaks verdict.schema.json, or None. Only what the schema uses."""
    for name in SCHEMA["required"]:
        if name not in verdict:
            return f'"{name}" is missing'
    for name, value in verdict.items():
        rule = SCHEMA["properties"].get(name)
        if rule is None:
            return f'"{name}" is not allowed'
        if not isinstance(value, str):
            return f'"{name}" must be a string'
        if "enum" in rule and value not in rule["enum"]:
            return f'"{name}" must be one of {", ".join(rule["enum"])}'
    return None


def number(value: Any, kind: type) -> Any:
    ok = isinstance(value, kind) or (kind is float and isinstance(value, int))
    return value if ok and not isinstance(value, bool) else None


def read_result(stdout: str, exit_code: int) -> AgentResult:
    """What the agent said: a verdict, or `stuck` with the reason it could not be used."""
    unusable = None
    try:
        data = json.loads(stdout)
    except ValueError:
        data, unusable = {}, "the agent's output was not JSON"
    if not isinstance(data, dict):
        data, unusable = {}, "the agent's output was not a JSON object"
    cost = number(data.get("total_cost_usd"), float)
    turns = number(data.get("num_turns"), int)

    if exit_code != 0:
        return stuck(f"the agent exited with exit code {exit_code}", cost, turns)
    if unusable:
        return stuck(unusable, cost, turns)
    if data.get("is_error"):
        return stuck(f"the agent reported an error: {str(data.get('result'))[:300]}", cost, turns)

    verdict = data.get("structured_output")
    if not isinstance(verdict, dict):
        try:
            verdict = json.loads(data.get("result"))
        except (ValueError, TypeError):
            verdict = None
    if not isinstance(verdict, dict):
        return stuck("the agent's output has no verdict", cost, turns)

    problem = schema_error(verdict)
    if problem:
        return stuck(f"the agent's verdict is not valid: {problem}", cost, turns)
    kind, summary = verdict["verdict"], verdict["summary"]
    question = verdict.get("question", "").strip() or None
    if kind == "question" and question is None:
        return stuck("the agent asked a question without writing one", cost, turns)
    reason = None
    if kind == "stuck":
        reason = verdict.get("reason") or summary or "the agent gave no reason"
    return AgentResult(kind, summary, question, reason, cost, turns)


def agent_environment(config: Config) -> dict[str, str]:
    """What the agent may see: the inherited basics, its own config directory and its token."""
    env = dict(config.child_environment)
    env["HOME"] = str(config.agent_home)
    env["CLAUDE_CONFIG_DIR"] = str(config.claude_config)
    if config.oauth_token:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = config.oauth_token
    return env


def command(config: Config) -> list[str]:
    schema = json.dumps(SCHEMA, separators=(",", ":"))
    return [
        *config.agent_bin,
        "-p",
        "--output-format", "json",
        "--json-schema", schema,
        "--model", config.agent_model,
        "--restricted",
        "--tools", TOOLS,
        "--permission-mode", "acceptEdits",
        "--allowedTools", ALLOWED,
        "--strict-mcp-config",
        "--no-session-persistence",
    ]  # fmt: skip


def stop_group(process: subprocess.Popen) -> None:
    """SIGTERM to the agent and everything it started; SIGKILL to what is left after 5 s."""
    with contextlib.suppress(ProcessLookupError, subprocess.TimeoutExpired):
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=GRACE_SECONDS)
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def stop_run(process: subprocess.Popen, name: str | None) -> None:
    """Stop a run: the container first (the `docker run` client alone leaves it), then the group.

    A kill that fails does not skip the rest: the container is removed, and the group stopped.
    """
    try:
        if name:
            container.stop(name)
    finally:
        stop_group(process)


def empty_config_directory(config: Config) -> None:
    """Remove and recreate the agent's config directory, so nothing one run wrote reaches the next.

    A CLAUDE.md or a settings file with a hook there would steer every later run. A link the
    agent put in the directory's place is removed, not followed.
    """
    path = config.claude_config
    if path.is_symlink() or path.is_file():
        path.unlink()
    else:
        shutil.rmtree(path, ignore_errors=True)
    path.mkdir(mode=0o700)


def run_agent(
    config: Config, run_id: int, prompt: str, started: Callable[[int], None] = lambda pid: None
) -> AgentResult:
    """Run the agent in the clone with the prompt on stdin and wait for it, up to the limit."""
    argv, env, name = command(config), agent_environment(config), None
    empty_config_directory(config)
    if config.container:
        name = container.run_name(config.home, run_id, "agent")
        argv, env = container.wrap(config, name, argv, agent=True, stdin=True)
    out_path = config.logs / f"run-{run_id}.out"
    err_path = config.logs / f"run-{run_id}.err"
    with out_path.open("wb") as out, err_path.open("wb") as err:
        try:
            process = subprocess.Popen(
                argv,
                cwd=config.work,
                env=env,
                stdin=subprocess.PIPE,
                stdout=out,
                stderr=err,
                start_new_session=True,  # its own process group, so the limit can stop all of it
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except OSError as problem:
            return stuck(f"the agent could not be started: {problem}")
        started(process.pid)  # recorded, so a restarted runner can stop an agent left running
        try:
            process.communicate(prompt, timeout=config.time_limit)
        except subprocess.TimeoutExpired:
            stop_run(process, name)
            return stuck(f"the agent was stopped at the time limit of {config.time_limit} s")
        except BaseException:
            stop_run(process, name)
            raise
        # The agent has ended. Anything it left running in its group goes too, before
        # the runner commits and the next run resets the clone under it.
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
    return read_result(out_path.read_text(encoding="utf-8", errors="replace"), process.returncode)
