"""Tier 2: the runner checks the agent's work itself, and flags what it should not have touched.

Every assertion has a message of its own: the gate self-test looks for it in the output.
"""

import json
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from factory.runner.checks import flags_for, is_test_file
from tests.runner.conftest import Runner, has_branch
from tests.runner.test_tasks import gone

StartRunner = Callable[..., Runner]


def test_a_run_whose_checks_fail_is_stuck_but_its_branch_is_pushed(
    start_runner: StartRunner, remote: Path
) -> None:
    runner = start_runner()
    run = runner.run_task(50, "failing-tests")
    assert run["status"] == "stuck", f"a run whose checks failed was not reported stuck: {run}"
    assert "checks failed" in run["reason"], f"the reason does not name the checks: {run}"
    assert "tier 1" in run["reason"], f"the reason does not name the tier that failed: {run}"
    assert run["checks"]["passed"] is False, f"failed checks are not reported as failed: {run}"
    assert "test_fake_failing" in run["checks"]["output"], (
        "the failing test's name is not in the checks' output"
    )
    assert has_branch(remote, "issue-50"), "a run whose checks failed pushed no branch"
    assert run["commit"], "a run whose checks failed has no commit"


def test_the_checks_of_a_good_run_pass_and_their_output_is_kept(start_runner: StartRunner) -> None:
    runner = start_runner()
    run = runner.run_task(51, "done")
    assert run["status"] == "done", f"a run whose checks pass did not end done: {run}"
    assert run["checks"]["passed"] is True, f"passed checks are not reported as passed: {run}"
    assert "1 passed" in run["checks"]["output"], "the checks' output is not in the run"
    assert run["flagged"] is False, f"an ordinary change was flagged: {run}"
    assert run["flags"] == [], f"an ordinary change has flags: {run}"


def test_no_checks_run_unless_the_agent_says_done(start_runner: StartRunner) -> None:
    runner = start_runner()
    for issue, mode in ((52, "question"), (53, "stuck"), (54, "no-change")):
        run = runner.run_task(issue, mode)
        assert run["checks"] == {"passed": None, "output": ""}, (
            f"the runner ran checks after a {mode} verdict: {run['checks']}"
        )
    assert not (runner.home / "work/gate-env.json").exists(), "the gate ran after a no-change run"


def test_the_checks_output_has_the_runners_secrets_masked(start_runner: StartRunner) -> None:
    token = "value-of-oauth-token"
    runner = start_runner(CLAUDE_CODE_OAUTH_TOKEN=token)
    run = runner.run_task(55, "failing-tests")
    output = run["checks"]["output"]
    assert "test_fake_failing" in output, f"the failing test is not in the output: {output}"
    assert token not in json.dumps(run), "the checks' output carried a token into the results"
    assert "fake failing test ***" in output, "the token in the checks' output was not masked"


def test_the_checks_get_no_secrets_and_no_model_token(start_runner: StartRunner) -> None:
    secrets = {
        "RUNNER_SECRET": "value-of-runner-secret",
        "RUNNER_GITHUB_TOKEN": "value-of-github-token",
        "GITHUB_TOKEN": "value-of-github-token-two",
        "GH_TOKEN": "value-of-gh-token",
        "CLAUDE_CODE_OAUTH_TOKEN": "value-of-oauth-token",
    }
    runner = start_runner(**secrets)
    run = runner.run_task(56, "done")
    assert run["status"] == "done", f"the run did not end done: {run}"
    dumped = (runner.home / "work/gate-env.json").read_text()
    seen = json.loads(dumped)
    assert seen["HOME"] == str(runner.home / "agent-home"), "the checks see the developer's HOME"
    for name, value in secrets.items():
        assert name not in seen, f"the checks' environment holds the name {name}"
        assert value not in dumped, f"the checks' environment holds the value of {name}"


def test_a_change_to_an_existing_test_is_flagged_and_does_not_stop_the_run(
    start_runner: StartRunner,
) -> None:
    runner = start_runner()
    run = runner.run_task(57, "edit-tests")
    assert run["status"] == "done", f"a flag changed the verdict: {run}"
    assert run["flagged"] is True, "a change to an existing test was not flagged"
    assert any("lab/test_seed.py" in flag for flag in run["flags"]), (
        f"no flag names the changed test: {run['flags']}"
    )


def test_a_change_under_github_is_flagged(start_runner: StartRunner) -> None:
    runner = start_runner()
    run = runner.run_task(58, "edit-github")
    assert run["status"] == "done", f"a flag changed the verdict: {run}"
    assert run["flagged"] is True, "a change under .github/ was not flagged"
    assert run["flags"] == ["changes .github/workflows/fake.yml"], (
        f"the flag does not name the workflow: {run['flags']}"
    )


def test_a_new_test_is_not_flagged(start_runner: StartRunner) -> None:
    runner = start_runner()
    run = runner.run_task(59, "new-test")
    assert run["status"] == "done", f"a new test ended the run {run['status']}"
    assert run["flagged"] is False, f"adding a new test was flagged: {run['flags']}"
    assert run["flags"] == [], f"adding a new test has flags: {run['flags']}"
    assert "2 passed" in run["checks"]["output"], "the new test was not part of the checks"


def test_a_continued_branch_is_flagged_for_the_whole_branch(start_runner: StartRunner) -> None:
    runner = start_runner()
    assert runner.run_task(60, "edit-tests")["flagged"] is True
    second = runner.run_task(60, "done")
    assert second["status"] == "done", f"the second run did not end done: {second}"
    assert second["flagged"] is True, "an earlier run's change to a test was forgotten"


def test_a_failing_tier_2_makes_the_run_stuck(start_runner: StartRunner) -> None:
    run = start_runner().run_task(62, "failing-tier-2")
    assert run["status"] == "stuck", f"a run whose tier 2 failed was not reported stuck: {run}"
    assert "tier 2" in run["reason"], f"the reason does not name tier 2: {run}"
    assert "tier 2 refused the change" in run["checks"]["output"]


def test_the_checks_see_only_what_was_committed(start_runner: StartRunner) -> None:
    run = start_runner().run_task(63, "hidden-conftest")
    assert run["status"] == "stuck", f"an ignored conftest.py hid a failing test: {run}"
    assert "test_fake_failing" in run["checks"]["output"]


def test_a_restarted_runner_stops_the_checks_its_predecessor_left(
    start_runner: StartRunner,
) -> None:
    runner = start_runner()
    assert runner.post(64, "slow-gate").status_code == 202
    pid_file = runner.home / "work/gate.pid"
    deadline = time.monotonic() + 15
    while not pid_file.exists() and time.monotonic() < deadline:
        time.sleep(0.1)
    shell, child = (int(p) for p in pid_file.read_text().split())
    runner.kill()
    assert not gone(shell), "the gate died with the runner; the test proves nothing"

    runner.start()
    deadline = time.monotonic() + 30  # CI's machine needed more than 5 s once (2026-12-16)
    while not (gone(shell) and gone(child)) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert gone(shell) and gone(child), "the checks left by a dead runner still run after a restart"
    assert runner.get("/results/64").json()["status"] == "stuck"


def test_checks_that_never_end_are_stopped_at_the_limit(start_runner: StartRunner) -> None:
    runner = start_runner(RUNNER_CHECK_LIMIT="2")
    started = time.monotonic()
    run = runner.run_task(61, "slow-gate", seconds=15)
    took = time.monotonic() - started
    assert run["status"] == "stuck", f"checks that never end did not end the run stuck: {run}"
    assert "time limit" in run["reason"], f"the reason does not name the time limit: {run}"
    assert run["checks"]["passed"] is False, "checks stopped at the limit were not reported failed"
    assert took < 10, f"the checks were stopped after {took:.0f} s"
    shell, child = (int(p) for p in (runner.home / "work/gate.pid").read_text().split())
    assert gone(shell), "the gate is still running after the check limit"
    assert gone(child), "a child of the gate is still running after the check limit"


def test_a_repository_without_a_gate_fails_its_checks(start_runner: StartRunner) -> None:
    runner = start_runner()
    run = runner.run_task(62, "no-gate")
    assert run["status"] == "stuck", f"a repository without a gate passed its checks: {run}"
    assert "no gate" in run["reason"], f"the reason does not say there is no gate: {run}"
    assert run["checks"]["passed"] is False, "a missing gate was not reported as failed checks"


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("tests/test_a.py", True),
        ("lab/tests/data.json", True),
        ("lab/test_a.py", True),
        ("lab/a_test.py", True),
        ("lab/conftest.py", True),
        ("lab/contest.py", False),
        ("lab/attest.py", False),
        ("lab/tests.py", False),
        ("lab/latest/a.py", False),
        ("lab/test_a.txt", False),
    ],
)
def test_which_paths_are_test_files(path: str, expected: bool) -> None:
    assert is_test_file(path) is expected, f"{path} is misjudged as a test file or not"


def test_flags_name_what_changed() -> None:
    changes = [
        ("M", "lab/test_a.py"),  # an existing test, changed
        ("D", "lab/tests/test_b.py"),  # an existing test, deleted
        ("A", "lab/test_new.py"),  # a new test: no flag
        ("M", "lab/app.py"),  # not a test: no flag
        ("A", ".github/workflows/x.yml"),
        ("D", ".github/CODEOWNERS"),
    ]
    assert flags_for(changes) == [
        "changes the existing test lab/test_a.py",
        "changes the existing test lab/tests/test_b.py",
        "changes .github/workflows/x.yml",
        "changes .github/CODEOWNERS",
    ], "the flags do not name what was changed"
    assert flags_for([("A", "lab/test_new.py"), ("M", "lab/app.py")]) == []


def test_a_new_file_that_changes_how_the_tests_run_is_flagged() -> None:
    changes = [
        ("A", "lab/conftest.py"),
        ("A", "lab/pytest.ini"),
        ("A", "lab/pyproject.toml"),
        ("A", "setup.cfg"),
        ("A", "sitecustomize.py"),
    ]
    assert len(flags_for(changes)) == 5, f"a new test configuration was not flagged: {changes}"


def test_a_change_to_what_the_checks_run_is_flagged() -> None:
    changes = [("M", "scripts/gate.sh"), ("M", "pyproject.toml"), ("M", "uv.lock")]
    assert flags_for(changes) == [
        "changes scripts/gate.sh, which the runner's checks depend on",
        "changes pyproject.toml, which the runner's checks depend on",
        "changes uv.lock, which the runner's checks depend on",
    ], "a change to the gate or the dependencies was not flagged"
