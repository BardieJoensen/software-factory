"""The runs table in SQLite. A row is written when a run starts and updated when it ends."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    issue INTEGER NOT NULL,
    branch TEXT NOT NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT,
    question TEXT,
    reason TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    cost_usd REAL,
    turns INTEGER,
    commit_sha TEXT
)
"""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def as_run(row: sqlite3.Row) -> dict[str, Any]:
    run = dict(row)
    run["commit"] = run.pop("commit_sha")  # COMMIT is an SQL word, so the column has another name
    return run


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        with self._connect() as db:
            db.execute(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        # One connection per call: the HTTP threads and the worker thread never share one.
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def _one(self, sql: str, *args: Any) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            row = db.execute(sql, args).fetchone()
        return as_run(row) if row else None

    def start_run(self, issue: int, branch: str, title: str) -> int:
        sql = "INSERT INTO runs (issue, branch, title, status, started_at) VALUES (?, ?, ?, ?, ?)"
        with closing(self._connect()) as db, db:
            return db.execute(sql, (issue, branch, title, "running", now())).lastrowid

    def finish_run(
        self,
        run_id: int,
        status: str,
        *,
        summary: str | None = None,
        question: str | None = None,
        reason: str | None = None,
        cost_usd: float | None = None,
        turns: int | None = None,
        commit: str | None = None,
    ) -> None:
        sql = """UPDATE runs SET status = ?, summary = ?, question = ?, reason = ?,
                 ended_at = ?, cost_usd = ?, turns = ?, commit_sha = ? WHERE run_id = ?"""
        values = (status, summary, question, reason, now(), cost_usd, turns, commit, run_id)
        with closing(self._connect()) as db, db:
            db.execute(sql, values)

    def running(self) -> dict[str, Any] | None:
        return self._one("SELECT * FROM runs WHERE status = 'running' ORDER BY run_id LIMIT 1")

    def latest(self, issue: int) -> dict[str, Any] | None:
        return self._one("SELECT * FROM runs WHERE issue = ? ORDER BY run_id DESC LIMIT 1", issue)

    def recent(self, limit: int = 100) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT * FROM runs ORDER BY run_id DESC LIMIT ?", (limit,))
            return [as_run(row) for row in rows.fetchall()]

    def interrupt_running(self) -> None:
        """At start-up: a run still marked running died with the last runner."""
        sql = "UPDATE runs SET status = 'stuck', reason = ?, ended_at = ? WHERE status = 'running'"
        with closing(self._connect()) as db, db:
            db.execute(sql, ("the runner restarted during the run", now()))
