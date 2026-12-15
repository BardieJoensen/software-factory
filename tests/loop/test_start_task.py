"""The `start-task` workflow: one approved task at a time becomes `Building`.

One run seeds every case, then a second run checks that nothing more happens
while a task is `Building`: the factory works on one task at a time.
"""

from dataclasses import dataclass

import pytest

from tests.loop.conftest import FakeGitHub, N8n, Writes, issue

START_TASK = "factory-start-task"


@dataclass
class TwoRuns:
    first: Writes
    second: Writes


@pytest.fixture(scope="module")
def runs(github: FakeGitHub, n8n: N8n) -> TwoRuns:
    github.seed(
        [
            # The lowest number, but a stranger's: never taken.
            issue(1, "Approved", title="A stranger's approved task", author="a-stranger"),
            # A pull request labelled Approved is not a task.
            issue(2, "Approved", title="A pull request", pull_request=True),
            issue(3, "Approved", title="The oldest approved task"),
            issue(4, "Ready for approval", title="Not approved yet"),
            issue(5, "Approved", title="A newer approved task"),
            issue(6, "Waiting for you", title="Waiting for an answer"),
            issue(7, "Approved", title="Approved but closed", state="closed"),
            issue(8, "Approved", title="The newest approved task"),
            # A stranger's issue in `Building` does not make the factory busy.
            issue(9, "Building", title="A stranger's building task", author="a-stranger"),
        ]
    )
    n8n.execute(START_TASK)
    first = github.writes()
    n8n.execute(START_TASK)
    return TwoRuns(first, github.writes())


def test_the_oldest_approved_task_becomes_building(runs: TwoRuns) -> None:
    assert runs.first.label_history(3) == [["Building"]], "the oldest approved task was not taken"
    assert runs.first.actions(3) == ["labels"], "start-task did more than set the label"


def test_only_one_task_is_started(runs: TwoRuns) -> None:
    for waiting in (5, 8):
        assert runs.first.label_history(waiting) == [], f"issue {waiting} was started as well"


def test_a_task_waits_while_another_is_building(runs: TwoRuns) -> None:
    # The second run sees issue 3 in `Building`, so the others keep waiting.
    assert runs.second.log == runs.first.log, "a second task was started while one is Building"


def test_a_strangers_task_is_never_started(runs: TwoRuns) -> None:
    for untouched in (1, 2, 4, 6, 7, 9):
        assert runs.second.actions(untouched) == [], f"issue {untouched} was touched"
