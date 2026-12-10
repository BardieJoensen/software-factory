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

# A closed list. A node type that is not here fails the lint, so a new kind of
# node (an HTTP Request, a Code node, a model) cannot be added without also
# deciding which rules apply to it. Only the GitHub node can write to GitHub.
ALLOWED_NODE_TYPES = {
    "n8n-nodes-base.scheduleTrigger",
    "n8n-nodes-base.manualTrigger",
    "n8n-nodes-base.github",
    "n8n-nodes-base.filter",
    "n8n-nodes-base.set",
}

# (workflow file name, node name) pairs that may set `Approved`. Only the
# developer approves a task, so this stays empty until the one path in the
# brief where n8n does it: after the developer answered the agent's question.
MAY_SET_APPROVED: set[tuple[str, str]] = set()

# A key whose name contains one of these holds a secret: accessToken, api_key,
# x-api-key, clientSecret, X-Runner-Secret, Authorization.
SECRET_WORDS = ("token", "secret", "password", "apikey", "authorization")
SECRET_PATTERNS = [
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}"),
]


def _walk(value: Any, path: str = ""):
    """Yield (path, key, value) for every dict entry and every list item, at any depth."""
    if isinstance(value, dict):
        for key, child in value.items():
            yield path, key, child
            yield from _walk(child, f"{path}/{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield path, f"[{index}]", child
            yield from _walk(child, f"{path}[{index}]")


def _names_a_secret(key: Any) -> bool:
    squeezed = re.sub(r"[^a-z]", "", str(key).lower())
    return any(word in squeezed for word in SECRET_WORDS)


def _literal(value: Any) -> bool:
    """A non-empty string that is not an n8n expression (those start with `=`)."""
    return isinstance(value, str) and bool(value) and not value.startswith("=")


def _secret_problems(workflow: dict[str, Any]) -> list[str]:
    problems = []
    for where, key, value in _walk(workflow):
        if _names_a_secret(key) and _literal(value):
            problems.append(f"credential value in the workflow at {where}/{key}")
        # Headers and query parameters are stored as {"name": ..., "value": ...} pairs.
        pair = value if isinstance(value, dict) else {}
        if _names_a_secret(pair.get("name")) and _literal(pair.get("value")):
            problems.append(f"credential value in the workflow at {where}/{key}/value")
        if isinstance(value, str) and any(p.search(value) for p in SECRET_PATTERNS):
            problems.append(f"something that looks like a token at {where}/{key}")
    return problems


def _has_owner_filter(nodes: list[dict[str, Any]]) -> bool:
    """A filter node that compares the issue's author with the owner's login."""
    for node in nodes:
        if node.get("type") != "n8n-nodes-base.filter":
            continue
        conditions = node.get("parameters", {}).get("conditions", {})
        for condition in conditions.get("conditions", []):
            compared = re.sub(r"\s", "", str(condition.get("leftValue", "")))
            operator = condition.get("operator", {})
            if (
                compared == "={{$json.user.login}}"
                and condition.get("rightValue") == OWNER
                and operator.get("operation") == "equals"
                and conditions.get("combinator") == "and"
            ):
                return True
    return False


def _rl_value(parameter: Any) -> Any:
    """The value of an n8n resource-locator parameter, or the parameter itself."""
    return parameter.get("value") if isinstance(parameter, dict) else parameter


def _labels_set(node: dict[str, Any]) -> list[str]:
    """Labels a GitHub node writes to an issue. An expression counts as one unknown label."""
    parameters = node.get("parameters", {})
    edit = parameters.get("editFields", {})
    if not isinstance(edit, dict):
        return [str(edit)]
    names = []
    for written in (edit.get("labels", []), parameters.get("labels", [])):
        if not isinstance(written, list):
            names.append(str(written))
            continue
        names += [str(entry.get("label", "")) for entry in written]
    return names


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

    problems += _secret_problems(workflow)

    reads_issues = any(
        node.get("type") == GITHUB_NODE
        and node.get("parameters", {}).get("operation") in ("getIssues", "getPullRequests")
        for node in nodes
    )
    if reads_issues and not _has_owner_filter(nodes):
        problems.append("reads issues but has no filter on the owner's login")

    for node in nodes:
        name = node.get("name", "?")
        if node.get("type") not in ALLOWED_NODE_TYPES:
            problems.append(f"{name}: node type {node.get('type')!r} is not on the allowed list")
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
