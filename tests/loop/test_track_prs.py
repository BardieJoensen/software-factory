"""The `track-prs` workflow: a pull request moves its issue to `Your QA`, then `Done`.

A pull request belongs to the issue its branch names (`issue-N`). One run seeds
every case; a second run checks that nothing is written twice.
"""

from dataclasses import dataclass

import pytest

from tests.loop.conftest import FakeGitHub, N8n, Writes, issue, pull

TRACK_PRS = "factory-track-prs"
FACTORY_PR = "<!-- factory:pr -->\nOpened by the factory."
STRANGER = "a-stranger"


@dataclass
class TwoRuns:
    first: Writes
    second: Writes


@pytest.fixture(scope="module")
def runs(github: FakeGitHub, n8n: N8n) -> TwoRuns:
    github.seed(
        [
            issue(20, "Building", title="Pull request opened by hand"),
            issue(21, "Your QA", title="Merged"),
            issue(22, "Your QA", title="Closed without a merge"),
            issue(23, "Building", title="A stranger's pull request"),
            issue(24, "Stuck", title="Dropped by the developer", state="closed"),
            issue(25, "Building", title="The factory's own pull request"),
            issue(26, "Approved", title="Sent back from QA"),
            issue(27, "Building", title="A stranger's issue", author=STRANGER),
            issue(28, "Done", title="Already done", state="closed"),
            issue(29, "Your QA", title="A newer pull request replaces a closed one"),
            issue(30, "Building", title="Merged while still building"),
            issue(31, "Ideas", title="Closed by a stranger's merge"),
        ],
        pulls=[
            pull(101, "issue-20", body="My own pull request"),
            pull(102, "issue-21", merged=True),
            pull(103, "issue-22", state="closed"),
            pull(104, "issue-23", author=STRANGER),
            pull(105, "issue-25", body=FACTORY_PR),
            pull(106, "issue-26", body=FACTORY_PR),
            pull(107, "issue-27"),
            pull(108, "feature-x"),
            pull(109, "issue-29", state="closed"),
            pull(110, "issue-29", body=FACTORY_PR),
            pull(111, "issue-30", merged=True),
            pull(112, "issue-31", author=STRANGER, merged=True),
            # A branch that only looks like an issue's.
            pull(113, "issue-20-old", merged=True),
        ],
    )
    n8n.execute(TRACK_PRS)
    first = github.writes()
    n8n.execute(TRACK_PRS)
    return TwoRuns(first, github.writes())


def test_a_pull_request_moves_a_building_task_to_your_qa(runs: TwoRuns) -> None:
    assert runs.first.label_history(20) == [["Your QA"]], "issue 20 did not reach Your QA"
    assert runs.first.states(20) == [], "an open pull request closed its issue"


def test_a_merge_makes_the_task_done_and_closes_it(runs: TwoRuns) -> None:
    for number in (21, 30):
        assert runs.first.label_history(number) == [["Done"]], f"issue {number} is not Done"
        assert runs.first.states(number) == ["closed"], f"issue {number} was not closed"


def test_a_pull_request_closed_without_a_merge_also_ends_in_done(runs: TwoRuns) -> None:
    assert runs.first.label_history(22) == [["Done"]], "a closed pull request left issue 22 open"
    assert runs.first.states(22) == ["closed"]


def test_an_issue_the_developer_closed_gets_done(runs: TwoRuns) -> None:
    assert runs.first.label_history(24) == [["Done"]], "a dropped task did not get Done"
    assert runs.first.states(24) == [], "an issue that is already closed was closed again"


def test_only_the_owners_pull_requests_and_issues_count(runs: TwoRuns) -> None:
    for untouched in (23, 27, 31):
        assert runs.first.actions(untouched) == [], f"issue {untouched} was relabelled"


def test_the_factorys_own_pull_request_is_left_to_the_factory(runs: TwoRuns) -> None:
    # The factory moves a task with its own pull request to `Your QA` when the run
    # is done. A task sent back from QA keeps its pull request open while it builds.
    for untouched in (25, 26):
        assert runs.first.actions(untouched) == [], f"issue {untouched} was relabelled"


def test_only_the_newest_pull_request_of_a_task_counts(runs: TwoRuns) -> None:
    assert runs.first.actions(29) == [], "an old, closed pull request ended a task that is in QA"


def test_nothing_else_is_touched(runs: TwoRuns) -> None:
    assert runs.first.actions(28) == [], "a task that is Done was written again"
    touched = {entry["issue"] for entry in runs.first.log}
    assert touched == {20, 21, 22, 24, 30}, f"unexpected writes: {sorted(touched)}"


def test_a_second_run_changes_nothing(runs: TwoRuns) -> None:
    assert runs.second.log == runs.first.log, "the second run wrote to GitHub again"
