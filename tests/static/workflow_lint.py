"""Static rules for the n8n workflow JSON in `factory/n8n/`.

`lint(path)` returns a list of problems, empty when the workflow is fine. The
rules are the ones a reviewer cannot be trusted to spot in a large JSON diff.
"""

import json
import re
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
LABELS = {label["name"] for label in json.loads((REPO / "factory" / "labels.json").read_text())}

OWNER = "BardieJoensen"
REPOSITORY = "software-factory"
GITHUB_NODE = "n8n-nodes-base.github"
GITHUB_CREDENTIAL_NAME = "GitHub (factory)"

# (workflow file name, node name) pairs that may set `Approved`. Only the
# developer approves a task, so this stays empty until the one path in the
# brief where n8n does it: after the developer answered the agent's question.
MAY_SET_APPROVED: set[tuple[str, str]] = set()

SECRET_KEYS = {"accesstoken", "password", "apikey", "token", "secret", "authorization"}
SECRET_PATTERNS = [
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}"),
]


def _walk(value: Any, path: str = ""):
    """Yield (path, key, value) for every key in nested dicts and lists."""
    if isinstance(value, dict):
        for key, child in value.items():
            yield path, key, child
            yield from _walk(child, f"{path}/{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk(child, f"{path}[{index}]")


def _rl_value(parameter: Any) -> Any:
    """The value of an n8n resource-locator parameter, or the parameter itself."""
    return parameter.get("value") if isinstance(parameter, dict) else parameter


def _labels_set(node: dict[str, Any]) -> list[str]:
    """Labels a GitHub node writes to an issue."""
    parameters = node.get("parameters", {})
    written = parameters.get("editFields", {}).get("labels", []) + parameters.get("labels", [])
    return [entry.get("label", "") for entry in written]


def _labels_read(node: dict[str, Any]) -> list[str]:
    """Labels a GitHub node filters issues by."""
    filters = node.get("parameters", {}).get("getRepositoryIssuesFilters", {})
    return [name.strip() for name in filters.get("labels", "").split(",") if name.strip()]


def lint(path: Path) -> list[str]:
    try:
        workflow = json.loads(path.read_text())
    except json.JSONDecodeError as error:
        return [f"not valid JSON: {error}"]

    problems: list[str] = []
    nodes = workflow.get("nodes")
    if not isinstance(nodes, list) or not isinstance(workflow.get("connections"), dict):
        return ["not an n8n workflow: needs `nodes` and `connections`"]

    for key in ("id", "name"):
        if not workflow.get(key):
            problems.append(f"missing `{key}`")
    if workflow.get("active") is not False:
        problems.append("`active` must be false: the developer activates it after import")

    types = {node.get("type") for node in nodes}
    if "n8n-nodes-base.manualTrigger" not in types:
        problems.append("no manual trigger: the gate and a demo cannot run it by hand")
    if "n8n-nodes-base.scheduleTrigger" not in types:
        problems.append("no schedule trigger: the factory polls on a schedule")

    for where, key, value in _walk(workflow):
        if key.lower() in SECRET_KEYS and isinstance(value, str) and value:
            problems.append(f"credential value in the workflow at {where}/{key}")
        if isinstance(value, str) and any(p.search(value) for p in SECRET_PATTERNS):
            problems.append(f"something that looks like a token at {where}/{key}")

    for node in nodes:
        name = node.get("name", "?")
        for reference in node.get("credentials", {}).values():
            extra = set(reference) - {"id", "name"}
            if extra:
                problems.append(f"{name}: credential reference carries {sorted(extra)}")
        if node.get("type") != GITHUB_NODE:
            continue

        parameters = node.get("parameters", {})
        target = (_rl_value(parameters.get("owner")), _rl_value(parameters.get("repository")))
        if target != (OWNER, REPOSITORY):
            problems.append(f"{name}: works on {target}, not {OWNER}/{REPOSITORY}")
        credential = node.get("credentials", {}).get("githubApi", {}).get("name")
        if credential != GITHUB_CREDENTIAL_NAME:
            problems.append(f"{name}: uses credential {credential!r}, not the factory's")

        for label in _labels_set(node) + _labels_read(node):
            if label.startswith("="):
                problems.append(f"{name}: label {label!r} is an expression; labels are literals")
            elif label not in LABELS:
                problems.append(f"{name}: label {label!r} is not a state in factory/labels.json")
        if "Approved" in _labels_set(node) and (path.name, name) not in MAY_SET_APPROVED:
            problems.append(f"{name}: sets `Approved`; only the developer approves a task")

    return problems
