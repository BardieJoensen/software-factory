"""One task at a time: start a run in a background thread and keep its record."""

import contextlib
import os
import signal
import sys
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path

from factory.runner.agent import AgentResult, run_agent, stuck
from factory.runner.config import Config
from factory.runner.prompt import render_prompt
from factory.runner.repo import GitError, Repo
from factory.runner.store import Store


@dataclass(frozen=True)
class Task:
    issue: int
    title: str
    spec: str
    comments: list[dict[str, str]]  # only the owner's

    @property
    def branch(self) -> str:
        return f"issue-{self.issue}"


def stop_leftover_agent(pid: int | None, config: Config) -> None:
    """Kill the process group of an agent a dead runner left behind.

    Only if that process still is our agent: its environment names our CLAUDE_CONFIG_DIR.
    A process id can be reused, and a stranger's process must never be killed.
    """
    if not pid:
        return
    try:
        environ = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    except OSError:
        return
    if f"CLAUDE_CONFIG_DIR={config.claude_config}".encode() in environ:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pid, signal.SIGKILL)


class Busy(Exception):
    def __init__(self, issue: int) -> None:
        self.issue = issue


class Runs:
    def __init__(self, config: Config) -> None:
        self.config = config
        for directory in (config.work.parent, config.logs):
            directory.mkdir(parents=True, exist_ok=True)
        config.claude_config.mkdir(mode=0o700, exist_ok=True)
        config.agent_home.mkdir(mode=0o700, exist_ok=True)
        self.store = Store(config.database)
        self.repo = Repo(config)
        for pid in self.store.running_agent_pids():
            stop_leftover_agent(pid, config)
        self.store.interrupt_running()
        self.lock = threading.Lock()

    def start(self, task: Task) -> int:
        """Record the run and start it. Returns the run id, or raises Busy."""
        with self.lock:  # the check and the new row happen together
            running = self.store.running()
            if running is not None:
                raise Busy(running["issue"])
            run_id = self.store.start_run(task.issue, task.branch, task.title)
        try:
            threading.Thread(target=self.execute, args=(run_id, task), daemon=True).start()
        except RuntimeError as problem:
            self.store.finish_run(run_id, "stuck", reason=f"the run could not start: {problem}")
            raise
        return run_id

    def masked(self, result: AgentResult) -> AgentResult:
        """The agent's own words with every secret the runner knows replaced by ***.

        The summary, question and reason end up in a public issue comment.
        """
        secrets = [self.config.secret, self.config.github_token, self.config.oauth_token]

        def mask(text: str | None) -> str | None:
            for secret in secrets:
                if text and secret:
                    text = text.replace(secret, "***")
            return text

        return replace(
            result,
            summary=mask(result.summary) or "",
            question=mask(result.question),
            reason=mask(result.reason),
        )

    def execute(self, run_id: int, task: Task) -> None:
        try:
            result, commit = self.work(run_id, task)
        except GitError as problem:
            result, commit = stuck(str(problem)), None
        except Exception as problem:  # whatever happens, the run must not stay "running"
            result, commit = stuck(f"the runner failed: {type(problem).__name__}: {problem}"), None
        record = {
            "summary": result.summary,
            "question": result.question,
            "reason": result.reason,
            "cost_usd": result.cost_usd,
            "turns": result.turns,
            "commit": commit,
        }
        # A run left "running" would block the factory until a restart. Try twice.
        for attempt in (1, 2):
            try:
                self.store.finish_run(run_id, result.verdict, **record)
                return
            except Exception as problem:
                print(f"runner: could not record run {run_id} ({problem})", file=sys.stderr)
                if attempt == 1:
                    time.sleep(2)

    def work(self, run_id: int, task: Task) -> tuple[AgentResult, str | None]:
        self.repo.prepare(task.branch)
        before = self.repo.head()
        prompt = render_prompt(task.issue, task.title, task.spec, task.comments)
        result = run_agent(
            self.config, run_id, prompt, lambda pid: self.store.set_agent_pid(run_id, pid)
        )
        result = self.masked(result)
        # Commit and push for every verdict: work in progress from a question survives.
        try:
            commit, beyond_main = self.repo.finish(task.branch, task.title)
        except GitError as problem:
            return replace(result, verdict="stuck", reason=f"after the agent: {problem}"), None
        # A branch continued from an earlier run is ahead of main already: what counts
        # is whether this run added a commit.
        if result.verdict == "done" and (beyond_main == 0 or self.repo.head() == before):
            return replace(
                result, verdict="stuck", reason="the agent said done but changed nothing"
            ), commit
        return result, commit
