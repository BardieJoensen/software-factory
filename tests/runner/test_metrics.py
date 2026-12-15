"""S08: what the factory did, per task and in total, from the runner's own record."""

import os
import subprocess
from pathlib import Path
from typing import Any

from factory.runner.metrics import per_task, render, totals
from factory.runner.store import Store
from tests.loop.conftest import REPO


def run(
    run_id: int,
    issue: int,
    status: str,
    *,
    minutes: float = 2,
    cost: float | None = 0.10,
    turns: int | None = 5,
    passed: bool | None = None,
    flagged: bool = False,
) -> dict[str, Any]:
    seconds = int(minutes * 60)
    return {
        "run_id": run_id,
        "issue": issue,
        "title": f"task {issue}",
        "status": status,
        "started_at": "2026-12-16T10:00:00+00:00",
        "ended_at": f"2026-12-16T10:{seconds // 60:02d}:{seconds % 60:02d}+00:00",
        "cost_usd": cost,
        "turns": turns,
        "checks": {"passed": passed, "output": ""},
        "flagged": flagged,
        "flags": ["changes the existing test lab/test_a.py"] if flagged else [],
    }


RUNS = [
    # 1: done at the first run.
    run(1, 1, "done", passed=True),
    # 2: a question, then done, flagged.
    run(2, 2, "question", minutes=1, cost=0.05, turns=3),
    run(3, 2, "done", minutes=3, passed=True, flagged=True),
    # 3: the checks failed, then a retry that was done.
    run(4, 3, "stuck", passed=False),
    run(5, 3, "done", passed=True),
    # 4: stuck for good; the agent's cost was not reported.
    run(6, 4, "stuck", cost=None, turns=None),
]


def test_each_task_is_summed_over_its_runs() -> None:
    tasks = {t.issue: t for t in per_task(RUNS)}
    assert list(tasks) == [1, 2, 3, 4], "the tasks are not listed in issue order"
    assert tasks[1].first_run_done and not tasks[2].first_run_done, "first-run success is wrong"
    assert (tasks[2].runs, tasks[2].questions, tasks[2].flagged) == (2, 1, True)
    assert (tasks[3].stuck, tasks[3].checks_failed, tasks[3].outcome) == (1, 1, "done")
    assert tasks[2].minutes == 4.0, f"task 2's time is {tasks[2].minutes}, not 4 minutes"
    assert round(tasks[2].cost, 2) == 0.15, f"task 2's cost is {tasks[2].cost}"
    assert tasks[4].cost == 0.0 and tasks[4].turns == 0, "a missing cost was not counted as 0"


def test_the_totals_add_up() -> None:
    total = totals(per_task(RUNS))
    assert (total.tasks, total.runs, total.done) == (4, 6, 3), f"the counts are wrong: {total}"
    assert total.first_run_done == 1, "the totals miscount first-run success"
    assert (total.questions, total.stuck_runs, total.checks_failed) == (1, 2, 1)
    assert total.flagged == 1
    assert round(total.cost, 2) == 0.45, f"the total cost is {total.cost}"
    assert total.turns == 23
    assert total.minutes == 12.0  # 2 + 1 + 3 + 2 + 2 + 2


def test_the_table_names_every_task_and_the_totals() -> None:
    text = render(per_task(RUNS), totals(per_task(RUNS)))
    for issue in (1, 2, 3, 4):
        assert f"| #{issue} |" in text, f"task {issue} is missing from the table"
    assert "1 of 4" in text, "the table does not say how many tasks were done at the first run"
    assert "$0.45" in text, "the table does not give the total cost"


def test_the_command_reads_the_runners_store_and_writes_the_file(tmp_path: Path) -> None:
    store = Store(tmp_path / "runner.sqlite")
    first = store.start_run(7, "issue-7", "a task")
    store.finish_run(first, "done", summary="did it", cost_usd=0.2, turns=4, checks_passed=True)
    out = tmp_path / "METRICS.md"
    printed = subprocess.run(
        ["scripts/factory-metrics.sh", "--out", str(out)],
        cwd=REPO,
        env={**os.environ, "RUNNER_HOME": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert printed.returncode == 0, f"factory-metrics failed: {printed.stderr}"
    assert "| #7 |" in printed.stdout, "factory-metrics printed no table"
    assert out.read_text() == printed.stdout, "the file is not what was printed"
