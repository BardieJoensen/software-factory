"""Tier 2: the run store, on a temporary SQLite file."""

import sqlite3
from contextlib import closing
from pathlib import Path

from factory.runner.store import Store


def test_runs_are_listed_newest_first_and_at_most_100(tmp_path: Path) -> None:
    store = Store(tmp_path / "runner.sqlite")
    ids = []
    for number in range(1, 106):
        run_id = store.start_run(number, f"issue-{number}", "t")
        store.finish_run(run_id, "done", summary="s")
        ids.append(run_id)
    listed = store.recent()
    assert len(listed) == 100
    assert listed[0]["run_id"] == ids[-1]
    assert listed[-1]["run_id"] == ids[5]


def test_the_latest_run_of_an_issue_wins(tmp_path: Path) -> None:
    store = Store(tmp_path / "runner.sqlite")
    store.finish_run(store.start_run(3, "issue-3", "t"), "question", question="Q?")
    second = store.start_run(3, "issue-3", "t")
    assert store.latest(3)["run_id"] == second
    assert store.latest(3)["status"] == "running"
    assert store.latest(4) is None


def test_interrupted_runs_become_stuck(tmp_path: Path) -> None:
    store = Store(tmp_path / "runner.sqlite")
    run_id = store.start_run(1, "issue-1", "t")
    store.interrupt_running()
    run = store.latest(1)
    assert run["run_id"] == run_id
    assert run["status"] == "stuck"
    assert store.running() is None


def test_a_run_carries_its_checks_and_flags(tmp_path: Path) -> None:
    store = Store(tmp_path / "runner.sqlite")
    run_id = store.start_run(1, "issue-1", "t")
    assert store.latest(1)["checks"] == {"passed": None, "output": ""}
    assert store.latest(1)["flagged"] is False
    store.finish_run(
        run_id, "stuck", checks_passed=False, checks_output="boom", flags=["changes .github/x"]
    )
    run = store.latest(1)
    assert run["checks"] == {"passed": False, "output": "boom"}
    assert run["flagged"] is True
    assert run["flags"] == ["changes .github/x"]
    assert "checks_passed" not in run and "checks_output" not in run


def test_a_database_from_before_the_checks_gets_the_new_columns(tmp_path: Path) -> None:
    path = tmp_path / "runner.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE runs (run_id INTEGER PRIMARY KEY AUTOINCREMENT, issue INTEGER NOT NULL,"
            " branch TEXT NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL, summary TEXT,"
            " question TEXT, reason TEXT, started_at TEXT NOT NULL, ended_at TEXT, cost_usd REAL,"
            " turns INTEGER, commit_sha TEXT, agent_pid INTEGER)"
        )
        db.execute(
            "INSERT INTO runs (issue, branch, title, status, started_at)"
            " VALUES (1, 'b', 't', 'done', 'x')"
        )
    run = Store(path).latest(1)
    assert run["checks"] == {"passed": None, "output": ""}
    assert run["flags"] == []
