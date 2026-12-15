"""What the factory did, per task and in total, from the runner's own record (S08).

    scripts/factory-metrics.sh [--out docs/METRICS.md]

Reads the runner's SQLite store (in RUNNER_HOME), prints a Markdown table, and with
--out writes the same table to a file for the report. A task is an issue; its runs are
every time the runner started the agent for it (after a question, a send-back or a retry).
"""

import argparse
import os
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from factory.runner.store import Store

DEFAULT_HOME = Path.home() / ".local/share/software-factory/runner"


@dataclass(frozen=True)
class Task:
    issue: int
    title: str
    runs: int
    first_run_done: bool  # done at the first run: no question, no retry
    questions: int
    stuck: int  # runs that ended stuck, for any reason
    checks_failed: int  # runs the agent called done that the runner's checks refused
    flagged: bool
    outcome: str  # the status of the last run
    minutes: float
    cost: float
    turns: int


@dataclass(frozen=True)
class Totals:
    tasks: int
    runs: int
    done: int  # tasks whose last run is done
    first_run_done: int
    questions: int
    stuck_runs: int
    checks_failed: int
    flagged: int
    minutes: float
    cost: float
    turns: int


def _minutes(run: dict[str, Any]) -> float:
    if not run.get("ended_at"):
        return 0.0
    took = datetime.fromisoformat(run["ended_at"]) - datetime.fromisoformat(run["started_at"])
    return took.total_seconds() / 60


def per_task(runs: Iterable[dict[str, Any]]) -> list[Task]:
    """One line per issue, over its runs in the order they ran. Running runs are left out."""
    by_issue: dict[int, list[dict[str, Any]]] = {}
    for run in sorted(runs, key=lambda r: r["run_id"]):
        if run["status"] != "running":
            by_issue.setdefault(run["issue"], []).append(run)
    tasks = []
    for issue, its in sorted(by_issue.items()):
        tasks.append(
            Task(
                issue=issue,
                title=its[-1]["title"],
                runs=len(its),
                first_run_done=its[0]["status"] == "done",
                questions=sum(r["status"] == "question" for r in its),
                stuck=sum(r["status"] == "stuck" for r in its),
                checks_failed=sum(r["checks"]["passed"] is False for r in its),
                flagged=any(r["flagged"] for r in its),
                outcome=its[-1]["status"],
                minutes=sum(_minutes(r) for r in its),
                cost=sum(r["cost_usd"] or 0.0 for r in its),
                turns=sum(r["turns"] or 0 for r in its),
            )
        )
    return tasks


def totals(tasks: list[Task]) -> Totals:
    return Totals(
        tasks=len(tasks),
        runs=sum(t.runs for t in tasks),
        done=sum(t.outcome == "done" for t in tasks),
        first_run_done=sum(t.first_run_done for t in tasks),
        questions=sum(t.questions for t in tasks),
        stuck_runs=sum(t.stuck for t in tasks),
        checks_failed=sum(t.checks_failed for t in tasks),
        flagged=sum(t.flagged for t in tasks),
        minutes=sum(t.minutes for t in tasks),
        cost=sum(t.cost for t in tasks),
        turns=sum(t.turns for t in tasks),
    )


def render(tasks: list[Task], total: Totals) -> str:
    lines = [
        "# Factory metrics",
        "",
        "From the runner's record: one line per task, summed over its runs.",
        "",
        "| Task | Title | Runs | First run done | Questions | Stuck | Checks refused "
        "| Flagged | Last run | Minutes | Cost | Turns |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for t in tasks:
        title = t.title.replace("|", "\\|")
        lines.append(
            f"| #{t.issue} | {title} | {t.runs} | {'yes' if t.first_run_done else 'no'} "
            f"| {t.questions} | {t.stuck} | {t.checks_failed} | {'yes' if t.flagged else 'no'} "
            f"| {t.outcome} | {t.minutes:.1f} | ${t.cost:.2f} | {t.turns} |"
        )
    per = total.tasks or 1
    lines += [
        "",
        f"- Tasks: {total.tasks}, runs: {total.runs}, last run done: {total.done} of {total.tasks}",
        f"- Done at the first run: {total.first_run_done} of {total.tasks}",
        f"- Questions: {total.questions}; stuck runs: {total.stuck_runs}, "
        f"of them refused by the runner's checks: {total.checks_failed}; flagged tasks: "
        f"{total.flagged}",
        f"- Cost: ${total.cost:.2f} in all, ${total.cost / per:.2f} per task; "
        f"turns: {total.turns}; agent time: {total.minutes:.0f} minutes, "
        f"{total.minutes / per:.1f} per task",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="also write the table to this file")
    args = parser.parse_args(argv)
    home = Path(os.environ.get("RUNNER_HOME") or DEFAULT_HOME).expanduser()
    database = home / "runner.sqlite"
    if not database.is_file():
        print(f"factory-metrics: no runner record at {database}", file=sys.stderr)
        return 2
    runs = Store(database).recent(limit=100_000)
    text = render(per_task(runs), totals(per_task(runs)))
    sys.stdout.write(text)
    if args.out:
        args.out.write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
