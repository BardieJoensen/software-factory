"""Prove the gate can fail.

Each case copies the repository to a scratch directory, injects one realistic
defect, runs one tier of the gate there, and requires two things: a non-zero
exit, and the output naming the check that was supposed to catch the defect.
The second part matters: a gate that fails for an unrelated reason has not
shown it can see the defect.

Run it through `scripts/gate-selftest.sh`. The cases mirror docs/GATE.md.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REFINE = Path("factory/n8n/refine.json")
START_TASK = Path("factory/n8n/start-task.json")
TRACK_PRS = Path("factory/n8n/track-prs.json")
COLLECT = Path("factory/n8n/collect-results.json")


def edit_workflow(
    scratch: Path, change: Callable[[dict], None], workflow_file: Path = REFINE
) -> None:
    path = scratch / workflow_file
    workflow = json.loads(path.read_text())
    change(workflow)
    path.write_text(json.dumps(workflow, indent=2))


def node(workflow: dict, name: str) -> dict:
    return next(n for n in workflow["nodes"] if n["name"] == name)


def edit_expression(scratch: Path, node_name: str, field: str, old: str, new: str) -> None:
    """Change one expression in the `Task for the model` style of node: a named assignment."""

    def change(workflow: dict) -> None:
        assignments = node(workflow, node_name)["parameters"]["assignments"]["assignments"]
        assignment = next(a for a in assignments if a["name"] == field)
        assert old in assignment["value"], f"the self-test no longer matches {node_name}/{field}"
        assignment["value"] = assignment["value"].replace(old, new)

    edit_workflow(scratch, change)


def unknown_label(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        labels = node(workflow, "Label: Refining")["parameters"]["editFields"]["labels"]
        labels[0]["label"] = "Refinement"

    edit_workflow(scratch, change)


def token_in_workflow(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        # Built at run time so this file does not itself trip the secret scan.
        node(workflow, "Get open issues")["parameters"]["accessToken"] = "ghp_" + "x9Y8" * 9

    edit_workflow(scratch, change)


def owner_check_removed(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        conditions = node(workflow, "Only issues written by the owner")["parameters"]["conditions"]
        # The comparison is now a constant, so every issue passes the filter.
        conditions["conditions"][0]["leftValue"] = "BardieJoensen"

    edit_workflow(scratch, change)


def state_skipped(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        labels = node(workflow, "Label: Refining")["parameters"]["editFields"]["labels"]
        labels[0]["label"] = "Approved"

    edit_workflow(scratch, change)


def prompt_edited_in_the_workflow(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        message = node(workflow, "Write the specification")["parameters"]["messages"]
        message["messageValues"][0]["message"] += "\nNever ask a question."

    edit_workflow(scratch, change)


def http_request_writes(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        parameters = node(workflow, "Get the comments")["parameters"]
        parameters["method"] = "PATCH"
        parameters["jsonBody"] = '{"labels": ["Approved"]}'

    edit_workflow(scratch, change)


def own_comment_counts_as_an_answer(scratch: Path) -> None:
    # Every comment by the owner's login counts as new, also the factory's own.
    edit_expression(
        scratch,
        "Task for the model",
        "needs_refining",
        ".lastIndexOf(true) + 1).some(",
        ".lastIndexOf(true) * 0).some(",
    )


def strangers_comments_are_feedback(scratch: Path) -> None:
    edit_expression(
        scratch,
        "Task for the model",
        "feedback",
        ".filter(c => c.user?.login === 'BardieJoensen' && !c.body.startsWith('<!-- factory:'))",
        ".filter(c => !c.body.startsWith('<!-- factory:'))",
    )


def marker_counts_from_anyone(scratch: Path) -> None:
    # A comment that starts with the marker counts as the factory's, whoever wrote it.
    edit_expression(
        scratch,
        "Task for the model",
        "feedback",
        "c.user?.login === 'BardieJoensen' && c.body.startsWith('<!-- factory:refine -->')",
        "c.body.startsWith('<!-- factory:refine -->')",
    )


def model_failure_goes_nowhere(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        # The chain's second output carries the failed items. Nothing listens to it any more.
        workflow["connections"]["Write the specification"]["main"][1] = []

    edit_workflow(scratch, change)


def model_thinks_first(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        del node(workflow, "Model: gemma4 on the server")["parameters"]["options"]["think"]

    edit_workflow(scratch, change)


def newest_task_first(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        assignments = node(workflow, "Choose the next task")["parameters"]["assignments"]
        approved = next(a for a in assignments["assignments"] if a["name"] == "approved")
        assert "(a, b) => a - b" in approved["value"], "the self-test no longer matches start-task"
        approved["value"] = approved["value"].replace("(a, b) => a - b", "(a, b) => b - a")

    edit_workflow(scratch, change, START_TASK)


def starts_while_building(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        conditions = node(workflow, "Nothing is building and a task is approved")["parameters"]
        kept = [
            c
            for c in conditions["conditions"]["conditions"]
            if c["leftValue"] != "={{ $json.building }}"
        ]
        assert len(kept) == 1, "the self-test no longer matches start-task"
        conditions["conditions"]["conditions"] = kept

    edit_workflow(scratch, change, START_TASK)


def strangers_pull_request(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        conditions = node(workflow, "Only pull requests opened by the owner")["parameters"]
        conditions["conditions"]["conditions"][0]["leftValue"] = "BardieJoensen"

    edit_workflow(scratch, change, TRACK_PRS)


def closed_pull_request_always_ends_the_task(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        assignments = node(workflow, "Link the pull request to its issue")["parameters"]
        ends = next(
            a for a in assignments["assignments"]["assignments"] if a["name"] == "ends_the_task"
        )
        ends["value"] = "={{ $json.state === 'closed' }}"

    edit_workflow(scratch, change, TRACK_PRS)


def building_before_the_runner_took_it(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        workflow["connections"]["Hand the task to the runner"]["main"][0] = [
            {"node": "Label: Building", "type": "main", "index": 0}
        ]

    edit_workflow(scratch, change, START_TASK)


def strangers_answer_approves(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        fields = node(workflow, "Was it answered?")["parameters"]["assignments"]["assignments"]
        answered = next(f for f in fields if f["name"] == "answered")
        owner = ".some(c => c.user?.login === 'BardieJoensen')"
        assert owner in answered["value"], "the self-test no longer matches collect-results"
        answered["value"] = answered["value"].replace(owner, ".some(c => true)")

    edit_workflow(scratch, change, COLLECT)


def strangers_comment_reaches_the_runner(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        fields = node(workflow, "Task for the runner")["parameters"]["assignments"]["assignments"]
        comments = next(f for f in fields if f["name"] == "comments")
        owner = ".filter(c => c.user?.login === 'BardieJoensen')"
        assert owner in comments["value"], "the self-test no longer matches start-task"
        comments["value"] = comments["value"].replace(owner, "")

    edit_workflow(scratch, change, START_TASK)
    # The runner drops a stranger's comment too (defence in depth), so both go.
    edit_source(
        scratch,
        "factory/runner/app.py",
        'comments = [c for c in body.get("comments", []) if c["author"] == config.owner]',
        'comments = body.get("comments", [])',
    )


def runner_secret_in_the_workflow(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        parameters = node(workflow, "Ask the runner")["parameters"]
        parameters["sendHeaders"] = True
        parameters["headerParameters"] = {
            "parameters": [{"name": "Authorization", "value": "Bearer the-shared-secret"}]
        }

    edit_workflow(scratch, change, COLLECT)


def second_pull_request(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        condition = node(workflow, "Has it a pull request?")["parameters"]["conditions"]
        condition["conditions"][0]["leftValue"] = "={{ false }}"

    edit_workflow(scratch, change, COLLECT)


def unknown_building_task_waits(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        fields = node(workflow, "The run")["parameters"]["assignments"]["assignments"]
        status = next(f for f in fields if f["name"] == "status")
        assert ", 404: 'stuck'" in status["value"], (
            "the self-test no longer matches collect-results"
        )
        status["value"] = status["value"].replace(", 404: 'stuck'", "")

    edit_workflow(scratch, change, COLLECT)


def summary_closes_issues(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        parameters = node(workflow, "Open the pull request")["parameters"]
        start = parameters["body"].index("String($('The run').item.json.summary).replace(")
        end = parameters["body"].index(" + '\\n\\nBuilt by the factory")
        parameters["body"] = (
            parameters["body"][:start] + "$('The run').item.json.summary" + parameters["body"][end:]
        )

    edit_workflow(scratch, change, COLLECT)


def pull_request_without_checks(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        parameters = node(workflow, "Open the pull request")["parameters"]
        checks = " + $('The run').item.json.checks }}"
        assert parameters["body"].endswith(checks), "the self-test no longer matches the body"
        parameters["body"] = parameters["body"][: -len(checks)] + " }}"

    edit_workflow(scratch, change, COLLECT)


def flagged_pull_request_not_labelled(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        del workflow["connections"]["Flagged?"]

    edit_workflow(scratch, change, COLLECT)


def refused_pull_request_fails(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        del node(workflow, "Open the pull request")["onError"]

    edit_workflow(scratch, change, COLLECT)


def failing_lab_test(scratch: Path) -> None:
    tests = scratch / "lab" / "tests"
    if not tests.exists():  # before the factory built the lab, there was no such folder
        tests.mkdir(parents=True)
        (scratch / "lab" / "__init__.py").write_text("")
        (tests / "__init__.py").write_text("")
    (tests / "test_planted.py").write_text(
        "def test_planted() -> None:\n    assert False, 'the planted lab test failed'\n"
    )


def edit_source(scratch: Path, name: str, old: str, new: str) -> None:
    """Change one piece of the runner's code in the scratch copy."""
    path = scratch / name
    text = path.read_text()
    assert old in text, f"the self-test no longer matches {name}"
    path.write_text(text.replace(old, new, 1))


def time_limit_ignored(scratch: Path) -> None:
    edit_source(
        scratch,
        "factory/runner/agent.py",
        "process.communicate(prompt, timeout=config.time_limit)",
        "process.communicate(prompt, timeout=None)",
    )


def second_task_accepted(scratch: Path) -> None:
    edit_source(scratch, "factory/runner/runs.py", "if running is not None:", "if False:")


def non_owner_task_accepted(scratch: Path) -> None:
    edit_source(scratch, "factory/runner/app.py", 'if body["author"] != config.owner:', "if False:")


def done_without_change_accepted(scratch: Path) -> None:
    edit_source(
        scratch,
        "factory/runner/runs.py",
        'result.verdict == "done" and (beyond_main == 0 or self.repo.head() == before)',
        'result.verdict == "done" and beyond_main < 0',
    )


def checks_skip_tier_2(scratch: Path) -> None:
    edit_source(
        scratch,
        "factory/runner/checks.py",
        "for tier in config.check_tiers:",
        'for tier in ["1"]:',
    )


def checks_see_uncommitted_files(scratch: Path) -> None:
    edit_source(scratch, "factory/runner/runs.py", "self.repo.only_the_commit()", "pass")


def checks_not_recorded(scratch: Path) -> None:
    edit_source(scratch, "factory/runner/checks.py", "started(process.pid)", "pass")


def metrics_count_the_last_run_as_the_first(scratch: Path) -> None:
    edit_source(
        scratch,
        "factory/runner/metrics.py",
        'first_run_done=its[0]["status"] == "done"',
        'first_run_done=its[-1]["status"] == "done"',
    )


def done_although_checks_failed(scratch: Path) -> None:
    edit_source(scratch, "factory/runner/runs.py", "if not checks.passed:", "if False:")


def change_to_existing_test_not_flagged(scratch: Path) -> None:
    edit_source(
        scratch,
        "factory/runner/checks.py",
        'elif is_test_file(path) and status != "A":',
        "elif False:",
    )


def agent_not_restricted(scratch: Path) -> None:
    edit_source(scratch, "factory/runner/agent.py", '"--restricted",', "")


def runners_git_uses_the_checkouts_git(scratch: Path) -> None:
    edit_source(
        scratch,
        "factory/runner/repo.py",
        'command += ["--git-dir", str(self.config.git_dir)]',
        "pass",
    )
    edit_source(
        scratch,
        "factory/runner/repo.py",
        'command += ["--work-tree", str(self.config.work)]',
        "pass",
    )


def agent_gets_the_runners_environment(scratch: Path) -> None:
    edit_source(
        scratch,
        "factory/runner/config.py",
        "return {name: environ[name] for name in INHERITED if name in environ}",
        "return dict(environ)",
    )


def runners_git_reads_global_config(scratch: Path) -> None:
    edit_source(
        scratch,
        "factory/runner/repo.py",
        '"GIT_CONFIG_GLOBAL": "/dev/null",',
        "",
    )


def proxy_allows_everything(scratch: Path) -> None:
    edit_source(
        scratch, "factory/runner/proxy.py", "if words[1].lower() not in ALLOWED:", "if False:"
    )


def agent_container_runs_as_root(scratch: Path) -> None:
    edit_source(
        scratch,
        "factory/runner/container.py",
        'f"{uid}:{gid}",\n        "--init"',
        '"0:0",\n        "--init"',
    )


def timed_out_container_left_running(scratch: Path) -> None:
    edit_source(
        scratch, "factory/runner/agent.py", "            container.stop(name)", "            pass"
    )


def agent_container_gets_the_token_of_the_checks(scratch: Path) -> None:
    edit_source(scratch, "factory/runner/checks.py", "agent=False", "agent=True")


def container_mounts_the_home(scratch: Path) -> None:
    edit_source(
        scratch,
        "factory/runner/container.py",
        "        flags += mount(config.claude_config)",
        "        flags += mount(config.claude_config) + mount(Path.home())",
    )


def container_on_the_default_network(scratch: Path) -> None:
    edit_source(
        scratch,
        "factory/runner/container.py",
        '["--network", network_name(config.home)]',
        '["--network", "bridge"]',
    )


def dot_git_written_through_a_link(scratch: Path) -> None:
    """The old code: the pointer written with a plain write, which follows a symlink."""
    edit_source(
        scratch,
        "factory/runner/repo.py",
        "    def point_to_git_dir(self) -> None:\n",
        "    def point_to_git_dir(self) -> None:\n"
        '        (self.config.work / ".git").write_text(f"gitdir: {self.config.git_dir}\\n")\n'
        "        return\n",
    )


def proxy_and_network_shared_by_all_homes(scratch: Path) -> None:
    edit_source(
        scratch,
        "factory/runner/container.py",
        "    return hashlib.sha256(str(home).encode()).hexdigest()[:8]",
        '    return "00000000"',
    )


def network_not_internal(scratch: Path) -> None:
    """The old code: a plain `docker network create` (Docker refuses `isolated` without it)."""
    edit_source(
        scratch,
        "factory/runner/container.py",
        '"--internal",\n            "-o", "com.docker.network.bridge.gateway_mode_ipv4=isolated", ',
        "",
    )


def claude_config_in_the_checks(scratch: Path) -> None:
    edit_source(
        scratch,
        "factory/runner/container.py",
        '    if agent:\n        variables["CLAUDE_CONFIG_DIR"] = str(config.claude_config)\n'
        "        flags += mount(config.claude_config)\n",
        "    flags += mount(config.claude_config)\n    if agent:\n"
        '        variables["CLAUDE_CONFIG_DIR"] = str(config.claude_config)\n',
    )


def claude_config_not_emptied(scratch: Path) -> None:
    edit_source(scratch, "factory/runner/agent.py", "    empty_config_directory(config)\n", "")


def failed_kill_skips_the_removal(scratch: Path) -> None:
    edit_source(
        scratch,
        "factory/runner/container.py",
        "        with contextlib.suppress(DockerError):\n            remove(name)",
        "        pass",
    )


def nothing(scratch: Path) -> None:
    pass


def shadow_path(scratch: Path, tool: str, broken: bool) -> str:
    """A PATH with every command the real PATH offers, where `tool` is missing or always fails."""
    shadow = scratch.parent / "bin-shadow"
    shadow.mkdir()
    for directory in os.environ["PATH"].split(os.pathsep):
        if not os.path.isdir(directory):
            continue
        for entry in os.scandir(directory):
            link = shadow / entry.name
            if entry.name != tool and not link.exists() and not link.is_symlink():
                link.symlink_to(entry.path)
    if broken:
        stub = shadow / tool
        stub.write_text("#!/bin/sh\nexit 1\n")
        stub.chmod(0o755)
    return str(shadow)


@dataclass
class Case:
    name: str
    inject: Callable[[Path], None]
    tier: str
    # Text the gate's output must contain. It is the failing assertion's own
    # evidence, not a test name: a test name is also printed when the test
    # breaks for an unrelated reason, such as Docker being unavailable.
    expect: str
    exit_code: int = 1  # what the gate must exit with
    hide: str | None = None  # a command to remove from the gate's PATH
    break_tool: str | None = None  # a command that fails every time it is called


CASES = [
    Case(
        "a workflow sets a label that is not a state",
        unknown_label,
        "1",
        "'Refinement' is not a state",
    ),
    Case(
        "a workflow carries a token",
        token_in_workflow,
        "1",
        "credential value in the workflow",
    ),
    Case(
        "a workflow skips a state (static)",
        state_skipped,
        "1",
        "only the developer approves",
    ),
    Case(
        "a workflow skips a state (loop)",
        state_skipped,
        "3",
        "At index 0 diff: ['Approved'] != ['Refining']",
    ),
    Case(
        "the owner check is removed (static)",
        owner_check_removed,
        "1",
        "no filter on the owner's login",
    ),
    Case(
        "a stranger's issue is picked up (loop)",
        owner_check_removed,
        "3",
        "issue 2 was relabelled",
    ),
    Case(
        "a prompt is changed in the workflow, not in its file",
        prompt_edited_in_the_workflow,
        "1",
        "its prompt differs from the files in factory/prompts/",
    ),
    Case(
        "an HTTP Request node writes to GitHub",
        http_request_writes,
        "1",
        "may only read (method GET)",
    ),
    Case(
        "the factory's own comment restarts refining (loop)",
        own_comment_counts_as_an_answer,
        "3",
        "went back to refining on the factory's own comment",
    ),
    Case(
        "a stranger's comment reaches the model (loop)",
        strangers_comments_are_feedback,
        "3",
        "a stranger's comment reached the model",
    ),
    Case(
        "a stranger forges the factory's comment (loop)",
        marker_counts_from_anyone,
        "3",
        "a stranger's text reached the model as the factory's",
    ),
    Case(
        "a failed model call strands the task in Refining (loop)",
        model_failure_goes_nowhere,
        "3",
        "was left in [['Refining']], not handed back",
    ),
    Case(
        "the model may spend its answer's token budget on thinking (loop)",
        model_thinks_first,
        "3",
        "the model is not told to answer without thinking first",
    ),
    Case(
        "start-task takes the newest approved task (loop)",
        newest_task_first,
        "3",
        "the oldest approved task was not taken",
    ),
    Case(
        "start-task starts a second task while one is building (loop)",
        starts_while_building,
        "3",
        "a second task was started while one is Building",
    ),
    Case(
        "track-prs reads pull requests without the owner filter (static)",
        strangers_pull_request,
        "1",
        "Get pull requests: reads issues but has no filter on the owner's login",
    ),
    Case(
        "track-prs acts on a stranger's pull request (loop)",
        strangers_pull_request,
        "3",
        "issue 23 was relabelled",
    ),
    Case(
        "track-prs ends a task that was approved again on its closed pull request (loop)",
        closed_pull_request_always_ends_the_task,
        "3",
        "a closed pull request ended task 32",
    ),
    Case(
        "start-task labels Building although the runner did not take the task (loop)",
        building_before_the_runner_took_it,
        "3",
        "a task was started while the runner was down",
    ),
    Case(
        "a stranger's comment approves a waiting task (loop)",
        strangers_answer_approves,
        "3",
        "issue 54 was relabelled",
    ),
    Case(
        "a stranger's comment reaches the runner, n8n and the runner both unfiltered (loop)",
        strangers_comment_reaches_the_runner,
        "3",
        "a stranger's comment reached the agent",
    ),
    Case(
        "the runner's secret is written into a workflow (static)",
        runner_secret_in_the_workflow,
        "1",
        "credential value in the workflow",
    ),
    Case(
        "a task sent back from QA gets a second pull request (loop)",
        second_pull_request,
        "3",
        "issue 50 did not go round again",
    ),
    Case(
        "collect-results waits for good on a Building task the runner does not know (loop)",
        unknown_building_task_waits,
        "3",
        "issue 56 stayed Building",
    ),
    Case(
        "the agent's summary can close another issue through the pull request (loop)",
        summary_closes_issues,
        "3",
        "the agent's summary can close another issue",
    ),
    Case(
        "the pull request does not carry the runner's checks (loop)",
        pull_request_without_checks,
        "3",
        "no check result",
    ),
    Case(
        "a flagged run's pull request is not labelled Flagged (loop)",
        flagged_pull_request_not_labelled,
        "3",
        "nothing was labelled Flagged",
    ),
    Case(
        "a pull request GitHub refuses fails collect-results at every poll (loop)",
        refused_pull_request_fails,
        "3",
        "n8n execute factory-collect-results failed",
    ),
    Case(
        "a lab test fails (static)",
        failing_lab_test,
        "1",
        "the planted lab test failed",
    ),
    Case(
        "the runner ignores the time limit",
        time_limit_ignored,
        "2",
        "the runner did not stop the hanging agent",
    ),
    Case(
        "the runner accepts a second task while one runs",
        second_task_accepted,
        "2",
        "a second task was accepted while a run was active",
    ),
    Case(
        "the runner accepts a task from someone who is not the owner",
        non_owner_task_accepted,
        "2",
        "a task by a non-owner was not refused with 403",
    ),
    Case(
        "the runner accepts done when the agent changed nothing",
        done_without_change_accepted,
        "2",
        "a done verdict without a change was accepted",
    ),
    Case(
        "the runner hands the agent a copy of its own environment",
        agent_gets_the_runners_environment,
        "2",
        "the agent's environment holds ['",
    ),
    Case(
        "the runner's git reads the developer's git config",
        runners_git_reads_global_config,
        "2",
        "the runner's git read the developer's git config",
    ),
    Case(
        "the runner reports done although its checks failed",
        done_although_checks_failed,
        "2",
        "a run whose checks failed was not reported stuck",
    ),
    Case(
        "the metrics count a task done at a later run as done at the first",
        metrics_count_the_last_run_as_the_first,
        "2",
        "first-run success is wrong",
    ),
    Case(
        "the runner runs only tier 1 of its checks",
        checks_skip_tier_2,
        "2",
        "a run whose tier 2 failed was not reported stuck",
    ),
    Case(
        "the runner checks files that the commit does not hold",
        checks_see_uncommitted_files,
        "2",
        "an ignored conftest.py hid a failing test",
    ),
    Case(
        "the runner does not record the process of its checks",
        checks_not_recorded,
        "2",
        "the checks left by a dead runner still run after a restart",
    ),
    Case(
        "the runner does not flag a change to an existing test",
        change_to_existing_test_not_flagged,
        "2",
        "a change to an existing test was not flagged",
    ),
    Case(
        "the runner starts the agent without --restricted",
        agent_not_restricted,
        "2",
        "the agent is not started with --restricted",
    ),
    Case(
        "the runner's git obeys the .git in the agent's checkout",
        runners_git_uses_the_checkouts_git,
        "2",
        "the agent's change to .git broke the run",
    ),
    Case(
        "the agent's container reaches a host outside the allowlist (the proxy allows everything)",
        proxy_allows_everything,
        "2",
        "the proxy tunnelled to a host outside the allowlist",
    ),
    Case(
        "the agent's container runs as root",
        agent_container_runs_as_root,
        "2",
        "the agent's container is started as root",
    ),
    Case(
        "the runner leaves a timed-out agent's container running",
        timed_out_container_left_running,
        "2",
        "the runner leaves a timed-out agent's container running",
    ),
    Case(
        "the checks' container gets the model token",
        agent_container_gets_the_token_of_the_checks,
        "2",
        "the checks' container got the model token",
    ),
    Case(
        "the agent's container mounts the developer's home",
        container_mounts_the_home,
        "2",
        "the container mounts more than the checkout",
    ),
    Case(
        "the agent's container is on the default network, not the internal one",
        container_on_the_default_network,
        "2",
        "the container is not on the internal network",
    ),
    Case(
        "the runner writes the .git pointer through a symlink the agent planted",
        dot_git_written_through_a_link,
        "2",
        "the runner wrote through the .git symlink",
    ),
    Case(
        "two runner homes share one proxy, one network and the run names",
        proxy_and_network_shared_by_all_homes,
        "2",
        "two runner homes share one proxy name",
    ),
    Case(
        "the agents' network is created without --internal",
        network_not_internal,
        "2",
        "the agents' network is not internal and isolated",
    ),
    Case(
        "the checks' container mounts the agent's config directory",
        claude_config_in_the_checks,
        "2",
        "the checks' container mounts the agent's config directory",
    ),
    Case(
        "the agent's config directory is not emptied before a run",
        claude_config_not_emptied,
        "2",
        "the container agent found what an earlier run left in its config",
    ),
    Case(
        "a container whose kill failed is not removed",
        failed_kill_skips_the_removal,
        "2",
        "a failed kill left the container behind",
    ),
    Case(
        "Docker is missing",
        nothing,
        "all",
        "missing prerequisite: docker",
        exit_code=2,
        hide="docker",
    ),
    Case(
        "the Docker daemon does not answer",
        nothing,
        "all",
        "missing prerequisite: a running Docker daemon",
        exit_code=2,
        break_tool="docker",
    ),
]


def copy_repository(target: Path) -> None:
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    )
    for name in listed.stdout.splitlines():
        source = REPO / name
        if not source.is_file():
            continue
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination, follow_symlinks=False)
    # The tests list files through git, so the copy has to be a repository too.
    subprocess.run(["git", "init", "-q"], cwd=target, check=True)


def run_case(case: Case) -> str | None:
    """Return None when the gate rejected the defect, otherwise what went wrong."""
    with tempfile.TemporaryDirectory(prefix="gate-selftest-") as temporary:
        scratch = Path(temporary) / "repo"
        scratch.mkdir()
        copy_repository(scratch)
        case.inject(scratch)

        # Reuse this checkout's environment; the scratch copy has the same dependencies.
        env = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(REPO / ".venv")}
        tool = case.hide or case.break_tool
        if tool:
            env["PATH"] = shadow_path(scratch, tool, broken=case.break_tool is not None)
        result = subprocess.run(
            ["scripts/gate.sh", case.tier], cwd=scratch, env=env, capture_output=True, text=True
        )

    output = result.stdout + result.stderr
    if result.returncode == 0:
        return "the gate passed"
    if case.expect not in output:
        return f"the gate failed, but not at `{case.expect}`:\n{output[-1500:]}"
    if result.returncode != case.exit_code:
        return f"the gate exited {result.returncode}, expected {case.exit_code}"
    return None


def main() -> int:
    """Run every case, or with `--only <text>` the cases whose name contains the text."""
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    cases = [case for case in CASES if only is None or only in case.name]
    if not cases:
        print(f"gate self-test: no case has {only!r} in its name")
        return 2
    failures = 0
    for case in cases:
        problem = run_case(case)
        if problem is None:
            print(f"rejected  tier {case.tier:<3}  {case.name}")
        else:
            failures += 1
            print(f"NOT REJECTED  tier {case.tier:<3}  {case.name}\n  {problem}")
    if failures:
        print(f"gate self-test: {failures} of {len(cases)} defects got through")
        return 1
    print(f"gate self-test: all {len(cases)} defects rejected")
    return 0


if __name__ == "__main__":
    sys.exit(main())
