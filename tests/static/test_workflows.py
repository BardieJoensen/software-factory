"""Tier 1: every workflow in the repository passes the lint, and the lint can fail."""

import copy
import json
from pathlib import Path

import pytest

from tests.static.workflow_lint import REPO, lint

WORKFLOWS = sorted((REPO / "factory" / "n8n").glob("*.json"))


def test_there_are_workflows_to_check() -> None:
    assert WORKFLOWS, "no workflow JSON found; the lint would pass on nothing"


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_workflow_passes_the_lint(path: Path) -> None:
    assert lint(path) == []


# The lint against known-bad workflows, built by breaking the real `refine`.


@pytest.fixture
def refine() -> dict:
    return json.loads((REPO / "factory" / "n8n" / "refine.json").read_text())


def node(workflow: dict, name: str) -> dict:
    return next(n for n in workflow["nodes"] if n["name"] == name)


def problems(workflow: dict, tmp_path: Path) -> str:
    path = tmp_path / "refine.json"
    path.write_text(json.dumps(workflow))
    return "\n".join(lint(path))


def test_lint_rejects_a_label_that_is_not_a_state(refine: dict, tmp_path: Path) -> None:
    node(refine, "Label: Refining")["parameters"]["editFields"]["labels"] = [{"label": "Refined"}]
    assert "'Refined' is not a state" in problems(refine, tmp_path)


def test_lint_rejects_a_filter_on_an_unknown_label(refine: dict, tmp_path: Path) -> None:
    node(refine, "Get open Ideas")["parameters"]["getRepositoryIssuesFilters"]["labels"] = "Idea"
    assert "'Idea' is not a state" in problems(refine, tmp_path)


def test_lint_rejects_a_workflow_that_approves(refine: dict, tmp_path: Path) -> None:
    node(refine, "Label: Refining")["parameters"]["editFields"]["labels"] = [{"label": "Approved"}]
    assert "only the developer approves" in problems(refine, tmp_path)


def test_lint_rejects_a_token_in_the_workflow(refine: dict, tmp_path: Path) -> None:
    with_key = copy.deepcopy(refine)
    node(with_key, "Get open Ideas")["parameters"]["accessToken"] = "anything"
    assert "credential value in the workflow" in problems(with_key, tmp_path)

    with_pattern = copy.deepcopy(refine)
    node(with_pattern, "Stub specification")["parameters"]["note"] = "ghp_" + "a1B2" * 9
    assert "looks like a token" in problems(with_pattern, tmp_path)


def test_lint_rejects_credential_data_in_a_reference(refine: dict, tmp_path: Path) -> None:
    node(refine, "Get open Ideas")["credentials"]["githubApi"]["data"] = {"server": "x"}
    assert "credential reference carries ['data']" in problems(refine, tmp_path)


def test_lint_rejects_another_repository(refine: dict, tmp_path: Path) -> None:
    node(refine, "Label: Refining")["parameters"]["repository"]["value"] = "another-repo"
    assert "not BardieJoensen/software-factory" in problems(refine, tmp_path)


def test_lint_rejects_an_active_workflow_without_a_manual_trigger(
    refine: dict, tmp_path: Path
) -> None:
    refine["active"] = True
    refine["nodes"] = [n for n in refine["nodes"] if n["name"] != "Run by hand"]
    found = problems(refine, tmp_path)
    assert "`active` must be false" in found
    assert "no manual trigger" in found


def test_lint_rejects_broken_json(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text('{"nodes": [')
    assert "not valid JSON" in lint(path)[0]
