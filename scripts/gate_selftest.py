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


def edit_workflow(scratch: Path, change: Callable[[dict], None]) -> None:
    path = scratch / REFINE
    workflow = json.loads(path.read_text())
    change(workflow)
    path.write_text(json.dumps(workflow, indent=2))


def node(workflow: dict, name: str) -> dict:
    return next(n for n in workflow["nodes"] if n["name"] == name)


def unknown_label(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        labels = node(workflow, "Label: Refining")["parameters"]["editFields"]["labels"]
        labels[0]["label"] = "Refinement"

    edit_workflow(scratch, change)


def token_in_workflow(scratch: Path) -> None:
    def change(workflow: dict) -> None:
        # Built at run time so this file does not itself trip the secret scan.
        node(workflow, "Get open Ideas")["parameters"]["accessToken"] = "ghp_" + "x9Y8" * 9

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


def nothing(scratch: Path) -> None:
    pass


def path_without(tool: str, scratch: Path) -> str:
    """A PATH with every command the real PATH offers, except `tool`."""
    shadow = scratch.parent / "bin-without"
    shadow.mkdir()
    for directory in os.environ["PATH"].split(os.pathsep):
        if not os.path.isdir(directory):
            continue
        for entry in os.scandir(directory):
            link = shadow / entry.name
            if entry.name != tool and not link.exists() and not link.is_symlink():
                link.symlink_to(entry.path)
    return str(shadow)


@dataclass
class Case:
    name: str
    inject: Callable[[Path], None]
    tier: str
    expect: str  # text the gate's output must contain
    without: str | None = None  # a command to hide from the gate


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
        "test_owner_idea_moves_to_ready_for_approval_with_one_comment",
    ),
    Case(
        "a stranger's issue is picked up",
        owner_check_removed,
        "3",
        "test_only_the_owners_open_ideas_are_touched",
    ),
    Case(
        "Docker is missing",
        nothing,
        "all",
        "missing prerequisite: docker",
        without="docker",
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
        if case.without:
            env["PATH"] = path_without(case.without, scratch)
        result = subprocess.run(
            ["scripts/gate.sh", case.tier], cwd=scratch, env=env, capture_output=True, text=True
        )

    output = result.stdout + result.stderr
    if result.returncode == 0:
        return "the gate passed"
    if case.expect not in output:
        return f"the gate failed, but not at `{case.expect}`:\n{output[-1500:]}"
    return None


def main() -> int:
    failures = 0
    for case in CASES:
        problem = run_case(case)
        if problem is None:
            print(f"rejected  tier {case.tier:<3}  {case.name}")
        else:
            failures += 1
            print(f"NOT REJECTED  tier {case.tier:<3}  {case.name}\n  {problem}")
    if failures:
        print(f"gate self-test: {failures} of {len(CASES)} defects got through")
        return 1
    print(f"gate self-test: all {len(CASES)} defects rejected")
    return 0


if __name__ == "__main__":
    sys.exit(main())
