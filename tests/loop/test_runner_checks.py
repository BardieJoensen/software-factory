"""S06 through the loop: the runner's own checks and flags reach the developer.

Real workflows, the real runner, the fake agent. A done task's pull request carries the
checks' output; a task whose tests fail is stuck with that output; a change to an
existing test is flagged on its pull request.
"""

from dataclasses import dataclass
from typing import Any

import pytest

from tests.loop.conftest import FakeGitHub, N8n, Writes, comment, issue
from tests.loop.test_runner_loop import COLLECT, START_TASK, spec, wait_for_the_run


@dataclass
class Checked:
    writes: Writes
    pulls: list[dict[str, Any]]


@pytest.fixture(scope="module")
def checked(github: FakeGitHub, n8n: N8n, runner: Any) -> Checked:
    github.seed(
        [
            issue(60, "Approved", title="Passes its checks"),
            issue(61, "Approved", title="Its tests fail"),
            issue(62, "Approved", title="Changes an existing test"),
        ],
        comments={
            60: [comment(spec("done"))],
            61: [comment(spec("failing-tests"))],
            62: [comment(spec("edit-tests"))],
        },
    )
    for number in (60, 61, 62):
        n8n.execute(START_TASK)
        wait_for_the_run(runner, number, seconds=60)
        n8n.execute(COLLECT)
    return Checked(github.writes(), list(github.state()["pulls"].values()))


def test_the_pull_request_carries_the_runners_checks(checked: Checked) -> None:
    (pull,) = checked.writes.pulls(60)
    assert "The runner's checks passed" in pull["body"], f"no check result: {pull['body']!r}"
    assert "````text" in pull["body"], "the checks' output is not in the pull request"
    assert "passed" in pull["body"].split("````text", 1)[1], "the pytest output is missing"


def test_failing_checks_make_the_task_stuck_with_their_output(checked: Checked) -> None:
    assert checked.writes.label_history(61) == [["Building"], ["Stuck"]], (
        f"a task whose tests fail was not stuck: {checked.writes.label_history(61)}"
    )
    assert checked.writes.pulls(61) == [], "a pull request was opened for failing work"
    (stuck,) = checked.writes.comments(61)
    assert "The runner's checks failed" in stuck, f"the failed checks are not shown: {stuck!r}"
    assert "test_fake_failing" in stuck, "the failing test's name is not in the comment"


def test_a_change_to_an_existing_test_is_flagged_on_its_pull_request(checked: Checked) -> None:
    assert checked.writes.label_history(62)[-1] == ["Your QA"], "a flagged task left QA"
    (pull,) = checked.writes.pulls(62)
    flagged = [
        entry
        for entry in checked.writes.log
        if entry["action"] == "labels" and entry["labels"] == ["Flagged"]
    ]
    assert flagged, "nothing was labelled Flagged"
    (opened,) = [p for p in checked.pulls if p["head"]["ref"] == "issue-62"]
    assert [e["issue"] for e in flagged] == [opened["number"]], (
        f"Flagged went on {[e['issue'] for e in flagged]}, not pull request {opened['number']}"
    )
    assert "lab/test_seed.py" in pull["body"], "the flag does not name the changed test"
    (done,) = checked.writes.comments(62)
    assert "Flagged: look closely." in done, "the issue comment does not warn"


def test_a_task_that_is_not_flagged_gets_no_flag(checked: Checked) -> None:
    (pull,) = checked.writes.pulls(60)
    assert "Flagged" not in pull["body"], "a clean change was flagged"
