"""One task at a time: start a run in a background thread and keep its record."""

import contextlib
import os
import signal
import sys
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path

from factory.runner import container
from factory.runner.agent import AgentResult, run_agent, stuck
from factory.runner.checks import Checks, flags_for, run_checks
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


@dataclass(frozen=True)
class Outcome:
    """What one run came to: the verdict, the commit on the remote, the checks and the flags."""

    result: AgentResult
    commit: str | None = None
    checks: Checks | None = None  # None when the runner ran no checks
    flags: tuple[str, ...] = ()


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
        if config.container:
            container.prepare(
                config
            )  # image, network, proxy, and the containers a dead runner left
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

    def mask(self, text: str) -> str:
        """`text` with every secret the runner knows replaced by ***."""
        for secret in (self.config.secret, self.config.github_token, self.config.oauth_token):
            if text and secret:
                text = text.replace(secret, "***")
        return text

    def masked(self, result: AgentResult) -> AgentResult:
        """The agent's own words with every secret the runner knows replaced by ***.

        The summary, question and reason end up in a public issue comment.
        """
        return replace(
            result,
            summary=self.mask(result.summary),
            question=self.mask(result.question) if result.question else None,
            reason=self.mask(result.reason) if result.reason else None,
        )

    def execute(self, run_id: int, task: Task) -> None:
        try:
            outcome = self.work(run_id, task)
        except GitError as problem:
            outcome = Outcome(stuck(str(problem)))
        except Exception as problem:  # whatever happens, the run must not stay "running"
            outcome = Outcome(stuck(f"the runner failed: {type(problem).__name__}: {problem}"))
        result, checks = outcome.result, outcome.checks
        record = {
            "summary": result.summary,
            "question": result.question,
            "reason": result.reason,
            "cost_usd": result.cost_usd,
            "turns": result.turns,
            "commit": outcome.commit,
            "checks_passed": checks.passed if checks else None,
            "checks_output": checks.output if checks else None,
            "flags": list(outcome.flags),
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

    def work(self, run_id: int, task: Task) -> Outcome:
        if self.config.container:
            container.ensure_ready(self.config)  # the proxy as configured, before every run
        self.repo.prepare(task.branch)
        before = self.repo.head()
        prompt = render_prompt(task.issue, task.title, task.spec, task.comments)
        result = run_agent(
            self.config, run_id, prompt, lambda pid: self.store.set_agent_pid(run_id, pid)
        )
        result = self.masked(result)
        # Commit and push for every verdict: work in progress from a question survives.
        # The checks run after that, on exactly the tree that was committed, so what they
        # write into the clone (caches, test output) can never end up in the commit.
        try:
            commit, beyond_main = self.repo.finish(task.branch, task.title)
            changes = self.repo.changed_files(task.branch) if beyond_main > 0 else []
        except GitError as problem:
            return Outcome(replace(result, verdict="stuck", reason=f"after the agent: {problem}"))
        # The agent chose the paths, and it holds a token: masked like its own words.
        flags = tuple(self.mask(flag) for flag in flags_for(changes))
        # A branch continued from an earlier run is ahead of main already: what counts
        # is whether this run added a commit. One exception: the run before ended stuck
        # with work on the branch (it could not run the tests, say). That work was never
        # delivered, so a retry that finds it complete may say done, and the checks decide.
        earlier = self.store.before(task.issue, run_id)
        undelivered = earlier is not None and earlier["status"] == "stuck"
        nothing_new = self.repo.head() == before and not undelivered
        if result.verdict == "done" and (beyond_main == 0 or nothing_new):
            reason = "the agent said done but changed nothing"
            return Outcome(replace(result, verdict="stuck", reason=reason), commit, None, flags)
        if result.verdict != "done":
            return Outcome(result, commit, None, flags)
        # The agent says done. The runner checks for itself.
        self.repo.only_the_commit()
        checks = run_checks(
            self.config, run_id, self.mask, lambda pid: self.store.set_agent_pid(run_id, pid)
        )
        if not checks.passed:
            result = replace(result, verdict="stuck", reason=checks.failure)
        return Outcome(result, commit, checks, flags)
