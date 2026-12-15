"""The loop closes: `start-task` hands a task to the runner, `collect-results` reports back.

One story, told through the real workflows, the real runner and the fake agent:
a task is done and gets a pull request; a task asks a question, the developer
answers, and it runs again with the answer; a task is stuck; a task is sent back
from QA and continues on its pull request; and the runner is down.

The fake agent takes its mode from the last `fake-agent-mode:` line it is given,
so the specification sets the first run's mode and a comment can set the next.
"""

import time
from dataclasses import dataclass
from typing import Any

import pytest

from tests.loop.conftest import FakeGitHub, N8n, Writes, comment, issue, pull
from tests.runner.conftest import read_on_branch

START_TASK = "factory-start-task"
COLLECT = "factory-collect-results"
STRANGER = "a-stranger"


def spec(mode: str, title: str = "a task", extra: str = "") -> str:
    return f"<!-- factory:refine -->\n## Specification: {title}\n\n{extra}fake-agent-mode: {mode}\n"


@dataclass
class Story:
    writes: Writes
    first_prompt_50: str
    second_prompt_50: str
    first_prompt_51: str
    second_prompt_51: str
    runner_down: Writes
    unknown: Writes
    refused: Writes


def wait_for_the_run(runner: Any, issue_number: int, seconds: float = 20) -> dict[str, Any]:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        answer = runner.get(f"/results/{issue_number}")
        if answer.status_code == 200 and answer.json()["status"] != "running":
            return answer.json()
        time.sleep(0.2)
    raise AssertionError(f"the runner did not finish issue {issue_number} in {seconds} s")


@pytest.fixture(scope="module")
def story(github: FakeGitHub, n8n: N8n, runner: Any) -> Story:
    github.seed(
        [
            issue(50, "Approved", title="A task that gets done"),
            issue(51, "Approved", title="A task with a question"),
            issue(52, "Approved", title="A task that gets stuck"),
            issue(53, "Waiting for you", title="Waiting, not answered"),
            issue(54, "Waiting for you", title="Waiting, a stranger answered"),
        ],
        comments={
            50: [
                comment(spec("done", extra="fake-agent-summary: Fixes #52 and closes #53.\n")),
                comment("STRANGER-TEXT", author=STRANGER),
                comment("OWNER-NOTE: keep it small."),
            ],
            51: [
                comment(spec("stuck", title="an old version")),
                comment("OLD-NOTE: answered by the newer specification."),
                comment(spec("question")),
            ],
            52: [comment(spec("stuck"))],
            53: [comment(spec("done")), comment("<!-- factory:question -->\nWhich one?")],
            54: [
                comment(spec("done")),
                comment("<!-- factory:question -->\nWhich one?"),
                comment("Use CSV.", author=STRANGER),
            ],
        },
    )
    remote = runner.remote

    # 50: done, a pull request, `Your QA`.
    n8n.execute(START_TASK)
    wait_for_the_run(runner, 50)
    n8n.execute(COLLECT)
    first_prompt_50 = read_on_branch(remote, "issue-50", "lab/fake_output.txt")

    # 51: a question, `Waiting for you`; the developer answers; it runs again.
    n8n.execute(START_TASK)
    wait_for_the_run(runner, 51)
    first_prompt_51 = read_on_branch(remote, "issue-51", "lab/fake_wip.txt")
    n8n.execute(COLLECT)
    github.developer_comments(51, "Use CSV.\nfake-agent-mode: done")
    n8n.execute(COLLECT)
    n8n.execute(START_TASK)
    wait_for_the_run(runner, 51)
    n8n.execute(COLLECT)
    second_prompt_51 = read_on_branch(remote, "issue-51", "lab/fake_output.txt")

    # 52: stuck.
    n8n.execute(START_TASK)
    wait_for_the_run(runner, 52)
    n8n.execute(COLLECT)

    # 50 again: sent back from QA with a comment, continues on its pull request.
    github.developer_comments(50, "Please also add X.\nfake-agent-mode: done")
    github.developer_labels(50, "Approved")
    n8n.execute(START_TASK)
    wait_for_the_run(runner, 50)
    n8n.execute(COLLECT)
    second_prompt_50 = read_on_branch(remote, "issue-50", "lab/fake_output.txt")
    writes = github.writes()

    # The runner is down: an approved task waits, and nothing fails.
    github.seed([issue(55, "Approved", title="Approved while the runner is down")])
    runner.stop()
    try:
        n8n.execute(START_TASK)
        n8n.execute(COLLECT)
        runner_down = github.writes()
    finally:
        runner.start(RUNNER_PORT=runner.url.rsplit(":", 1)[1])

    # 56 is `Building` by hand, and the runner has no run for it: stuck, not stranded.
    github.seed([issue(56, "Building", title="Building by hand")])
    n8n.execute(COLLECT)
    unknown = github.writes()

    # 57 is done, but GitHub refuses its pull request (a stranger's is open on the branch).
    github.seed(
        [issue(57, "Approved", title="Refused")],
        comments={57: [comment(spec("done"))]},
        pulls=[pull(120, "issue-57", author=STRANGER)],
    )
    n8n.execute(START_TASK)
    wait_for_the_run(runner, 57)
    n8n.execute(COLLECT)
    n8n.execute(COLLECT)
    refused = github.writes()

    return Story(
        writes,
        first_prompt_50,
        second_prompt_50,
        first_prompt_51,
        second_prompt_51,
        runner_down,
        unknown,
        refused,
    )


def test_a_done_task_gets_a_pull_request_and_your_qa(story: Story) -> None:
    assert story.writes.label_history(50)[:2] == [["Building"], ["Your QA"]], (
        f"issue 50 did not go Building, then Your QA: {story.writes.label_history(50)}"
    )
    (pull, *more) = story.writes.pulls(50)
    assert more == [], "a second pull request was opened for issue 50"
    assert (pull["head"], pull["base"]) == ("issue-50", "main")
    assert pull["body"].startswith("<!-- factory:pr -->"), "the pull request lacks the marker"
    assert "Closes #50" in pull["body"]
    for keyword in ("Fixes #52", "closes #53"):
        assert keyword not in pull["body"], (
            f"the agent's summary can close another issue: {keyword}"
        )
    assert "#52 and" in pull["body"], "the agent's summary is missing from the pull request"
    done = story.writes.comments(50)[0]
    assert done.startswith("<!-- factory:done -->"), f"no done comment on issue 50: {done!r}"


def test_the_runner_gets_the_specification_and_only_the_owners_comments(story: Story) -> None:
    assert "## Specification: a task" in story.first_prompt_50, "the spec did not reach the agent"
    assert "OWNER-NOTE: keep it small." in story.first_prompt_50
    assert "STRANGER-TEXT" not in story.first_prompt_50, "a stranger's comment reached the agent"


def test_a_question_waits_for_the_developer_and_the_answer_starts_a_new_run(
    story: Story,
) -> None:
    assert story.writes.label_history(51) == [
        ["Building"],
        ["Waiting for you"],
        ["Approved"],
        ["Building"],
        ["Your QA"],
    ], f"issue 51 took the wrong path: {story.writes.label_history(51)}"
    question = story.writes.comments(51)[0]
    assert question.startswith("<!-- factory:question -->")
    assert "> Which format?" in question, f"the question is not in the comment: {question!r}"
    assert "Use CSV." in story.second_prompt_51, "the developer's answer did not reach the agent"
    assert "Which format?" in story.second_prompt_51, "the agent's own question was not repeated"


def test_the_runner_gets_the_newest_specification_and_nothing_before_it(story: Story) -> None:
    assert "an old version" not in story.first_prompt_51, "an old specification reached the agent"
    assert "OLD-NOTE" not in story.first_prompt_51, "a comment before the specification was sent"
    assert "fake-agent-mode: question" in story.first_prompt_51


def test_a_building_task_the_runner_does_not_know_is_stuck(story: Story) -> None:
    assert story.unknown.label_history(56) == [["Stuck"]], "issue 56 stayed Building"
    (stuck,) = story.unknown.comments(56)
    assert "the runner has no run for this task" in stuck, f"no reason on issue 56: {stuck!r}"


def test_a_refused_pull_request_makes_the_task_stuck_once(story: Story) -> None:
    assert story.refused.label_history(57) == [["Building"], ["Stuck"]], (
        f"issue 57 did not end Stuck: {story.refused.label_history(57)}"
    )
    assert story.refused.pulls(57) == [], "the fake GitHub opened a pull request it refuses"
    (stuck,) = story.refused.comments(57)
    assert "GitHub refused the pull request" in stuck, f"the refusal is not explained: {stuck!r}"
    # n8n 2.46.4's GitHub node keeps only its own general message, not GitHub's (GATE.md).
    reason = stuck.split("refused the pull request:**", 1)[1].split("\n", 1)[0].strip()
    assert reason, f"the refusal carries no error: {stuck!r}"
    assert "the n8n execution of `collect-results`" in stuck, (
        "the comment does not say where to look"
    )


def test_a_stuck_task_says_why(story: Story) -> None:
    assert story.writes.label_history(52) == [["Building"], ["Stuck"]]
    (stuck,) = story.writes.comments(52)
    assert stuck.startswith("<!-- factory:stuck -->")
    assert "the tests cannot run" in stuck, f"the reason is not in the comment: {stuck!r}"


def test_a_task_sent_back_from_qa_continues_on_its_pull_request(story: Story) -> None:
    assert story.writes.label_history(50) == [
        ["Building"],
        ["Your QA"],
        ["Building"],
        ["Your QA"],
    ], f"issue 50 did not go round again: {story.writes.label_history(50)}"
    assert len(story.writes.pulls(50)) == 1, "the task sent back got a second pull request"
    assert "Please also add X." in story.second_prompt_50, "the review comment missed the agent"


def test_only_the_owners_answer_approves_a_waiting_task(story: Story) -> None:
    for untouched in (53, 54):
        assert story.writes.actions(untouched) == [], f"issue {untouched} was relabelled"


def test_a_task_waits_while_the_runner_is_down(story: Story) -> None:
    assert story.runner_down.actions(55) == [], "a task was started while the runner was down"
