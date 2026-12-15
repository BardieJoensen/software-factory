"""Static rules for the n8n workflow JSON in `factory/n8n/`.

`lint(path)` returns a list of problems, empty when the workflow is fine. The
rules are the ones a reviewer cannot be trusted to spot in a large JSON diff.
"""

import json
import re
from pathlib import Path
from typing import Any

from factory.prompts import embed

REPO = Path(__file__).resolve().parents[2]
LABELS = {label["name"] for label in json.loads((REPO / "factory" / "labels.json").read_text())}

OWNER = "BardieJoensen"
REPOSITORY = "software-factory"
GITHUB_NODE = "n8n-nodes-base.github"
HTTP_NODE = "n8n-nodes-base.httpRequest"
FILTER_NODE = "n8n-nodes-base.filter"
CHAIN_NODE = "@n8n/n8n-nodes-langchain.chainLlm"
OLLAMA_NODE = "@n8n/n8n-nodes-langchain.lmChatOllama"
GITHUB_CREDENTIAL_NAME = "GitHub (factory)"
OLLAMA_CREDENTIAL_NAMES = {"Ollama (server)", "Ollama (laptop)"}
# The only address an HTTP Request node may call, and only to read.
GITHUB_API = f"https://api.github.com/repos/{OWNER}/{REPOSITORY}/"
# Node settings that let items through a filter that failed.
FILTER_OVERRIDES = {"onError", "continueOnFail", "alwaysOutputData"}
HTTP_OPTIONS = {"response": {"response": {"fullResponse": True}}}
# The runner, on the developer's machine as n8n's container sees it (D019, D049).
RUNNER_URL = "http://host.docker.internal:8377/"
RUNNER_CREDENTIAL_NAME = "Runner (factory)"
RUNNER_OPTIONS = {"response": {"response": {"fullResponse": True, "neverError": True}}}
# What the GitHub node must never do: merging is the developer's, and the factory's
# token changes issues and pull requests, never files (D012).
FORBIDDEN_GITHUB = {("pullRequest", "merge"), ("file", None), ("release", None)}

# A closed list. A node type that is not here fails the lint, so a new kind of
# node (a Code node, another model) cannot be added without also deciding which
# rules apply to it. Only the GitHub node can write to GitHub: the HTTP Request
# node may read from this repository and nothing else (see `_http_problems`).
ALLOWED_NODE_TYPES = {
    "n8n-nodes-base.scheduleTrigger",
    "n8n-nodes-base.manualTrigger",
    GITHUB_NODE,
    HTTP_NODE,
    FILTER_NODE,
    "n8n-nodes-base.if",
    "n8n-nodes-base.set",
    CHAIN_NODE,
    OLLAMA_NODE,
}

# (workflow file name, node name) pairs that may set `Approved`. Only the
# developer approves a task. The one path in the brief where n8n does it is
# after the developer answered the agent's question in a comment.
MAY_SET_APPROVED: set[tuple[str, str]] = {
    ("collect-results.json", "Label: Approved (you answered)"),
}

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


def _squeezed(value: Any) -> str:
    return re.sub(r"\s", "", str(value))


def _is_owner_filter(node: dict[str, Any] | None) -> bool:
    """A filter node that compares the issue's author with the owner's login."""
    if node is None or node.get("type") != FILTER_NODE:
        return False
    conditions = node.get("parameters", {}).get("conditions", {})
    return conditions.get("combinator") == "and" and any(
        _squeezed(condition.get("leftValue", "")) == "={{$json.user?.login??''}}"
        and condition.get("rightValue") == OWNER
        and condition.get("operator", {}).get("operation") == "equals"
        for condition in conditions.get("conditions", [])
    )


def _unfiltered_readers(workflow: dict[str, Any]) -> list[str]:
    """Nodes that list issues or pull requests and hand them on without the owner filter."""
    by_name = {node.get("name"): node for node in workflow["nodes"]}
    found = []
    for node in workflow["nodes"]:
        operation = node.get("parameters", {}).get("operation")
        if node.get("type") != GITHUB_NODE or operation not in ("getIssues", "getPullRequests"):
            continue
        outputs = workflow["connections"].get(node.get("name"), {}).get("main", [])
        targets = [link.get("node") for output in outputs for link in output or []]
        if not targets or not all(_is_owner_filter(by_name.get(target)) for target in targets):
            found.append(node.get("name", "?"))
    return found


def _reads_around_the_filter(workflow: dict[str, Any]) -> list[str]:
    """Expressions that take items straight from a node that lists issues or pull requests.

    `$('Get all issues').all()` in a Set node would hand a stranger's issue on, although
    the reader itself is followed by the owner filter.
    """
    readers = [
        node.get("name", "")
        for node in workflow["nodes"]
        if node.get("type") == GITHUB_NODE
        and node.get("parameters", {}).get("operation") in ("getIssues", "getPullRequests")
    ]
    found = []
    for node in workflow["nodes"]:
        name = node.get("name", "?")
        for _, _, value in _walk(node.get("parameters", {})):
            if not isinstance(value, str):
                continue
            for reader in readers:
                if f"$('{reader}')" in value or f'$("{reader}")' in value:
                    found.append(f"{name}: reads {reader!r} around the owner filter")
    return found


def _runner_problems(node: dict[str, Any]) -> list[str]:
    """A call to the runner: POST /tasks or GET /results/<issue>, with the runner's credential.

    The shared secret is in the credential (a header n8n adds); the JSON names it only.
    """
    name = node.get("name", "?")
    parameters = node.get("parameters", {})
    url = str(parameters.get("url", "")).removeprefix("=")
    method = parameters.get("method")
    problems = []
    body = {"sendBody", "specifyBody", "jsonBody"}
    allowed = {"method", "url", "authentication", "genericAuthType", "options"}
    if method == "POST":
        allowed |= body
        if url != RUNNER_URL + "tasks":
            problems.append(f"{name}: may only POST to {RUNNER_URL}tasks")
        if parameters.get("specifyBody") != "json" or parameters.get("sendBody") is not True:
            problems.append(f"{name}: a task goes to the runner as a JSON body")
    elif method == "GET":
        if not url.startswith(RUNNER_URL + "results/"):
            problems.append(f"{name}: may only GET {RUNNER_URL}results/")
    else:
        problems.append(f"{name}: may only POST a task or GET a result from the runner")
    extra = sorted(set(parameters) - allowed)
    if extra or parameters.get("options") != RUNNER_OPTIONS or ".." in url:
        problems.append(f"{name}: a call to the runner has settings beyond its own: {extra}")
    if (parameters.get("authentication"), parameters.get("genericAuthType")) != (
        "genericCredentialType",
        "httpHeaderAuth",
    ):
        problems.append(f"{name}: a call to the runner must use the runner's header credential")
    credential = node.get("credentials", {}).get("httpHeaderAuth", {}).get("name")
    if credential != RUNNER_CREDENTIAL_NAME or set(node.get("credentials", {})) != {
        "httpHeaderAuth"
    }:
        problems.append(f"{name}: uses credential {credential!r}, not the runner's")
    return problems


def _http_problems(node: dict[str, Any]) -> list[str]:
    """An HTTP Request node may read from this repository, or call the runner. Nothing else."""
    name = node.get("name", "?")
    parameters = node.get("parameters", {})
    if str(parameters.get("url", "")).removeprefix("=").startswith(RUNNER_URL):
        return _runner_problems(node)
    problems = []
    # A closed list of settings: a proxy, a header or a body is another way out or in.
    extra = sorted(
        set(parameters) - {"method", "url", "authentication", "nodeCredentialType", "options"}
    )
    if extra or parameters.get("options", {}) not in ({}, HTTP_OPTIONS):
        problems.append(f"{name}: an HTTP Request node has settings beyond a plain read: {extra}")
    if ".." in str(parameters.get("url", "")):
        problems.append(f"{name}: an HTTP Request node may only call {GITHUB_API}")
    if parameters.get("method") != "GET":
        problems.append(f"{name}: an HTTP Request node may only read (method GET)")
    if not str(parameters.get("url", "")).removeprefix("=").startswith(GITHUB_API):
        problems.append(f"{name}: an HTTP Request node may only call {GITHUB_API}")
    if (parameters.get("authentication"), parameters.get("nodeCredentialType")) != (
        "predefinedCredentialType",
        "githubApi",
    ):
        problems.append(f"{name}: an HTTP Request node must use the GitHub credential type")
    credential = node.get("credentials", {}).get("githubApi", {}).get("name")
    if credential != GITHUB_CREDENTIAL_NAME:
        problems.append(f"{name}: uses credential {credential!r}, not the factory's")
    return problems


def _model_problems(node: dict[str, Any]) -> list[str]:
    name = node.get("name", "?")
    problems = []
    credential = node.get("credentials", {}).get("ollamaApi", {}).get("name")
    if credential not in OLLAMA_CREDENTIAL_NAMES:
        problems.append(f"{name}: uses credential {credential!r}, not one of the factory's models")
    if not _literal(node.get("parameters", {}).get("model")):
        problems.append(f"{name}: the model name must be written out in the workflow")
    return problems


def _labels_compared(node: dict[str, Any]) -> list[str]:
    """Labels a filter node compares an issue's label names with."""
    if node.get("type") != FILTER_NODE:
        return []
    conditions = node.get("parameters", {}).get("conditions", {}).get("conditions", [])
    return [
        str(condition.get("rightValue", ""))
        for condition in conditions
        if _squeezed(condition.get("leftValue", "")) == "={{$json.labels.map(l=>l.name)}}"
    ]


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

    for reader in _unfiltered_readers(workflow):
        problems.append(f"{reader}: reads issues but has no filter on the owner's login after it")
    problems += _reads_around_the_filter(workflow)

    # A prompt is a versioned file. The workflow carries a copy, and it must be that file's text.
    problems += embed.problems(path)
    known_prompts = embed.prompt_nodes(path.name)

    for node in nodes:
        name = node.get("name", "?")
        # A disabled node passes its input on untouched, so a disabled filter filters nothing.
        if node.get("disabled"):
            problems.append(f"{name}: is disabled; remove a node instead of disabling it")
        if node.get("type") == FILTER_NODE and FILTER_OVERRIDES & set(node):
            problems.append(f"{name}: a filter must stop the run when it fails, not pass items on")
        if node.get("type") not in ALLOWED_NODE_TYPES:
            problems.append(f"{name}: node type {node.get('type')!r} is not on the allowed list")
        for reference in node.get("credentials", {}).values():
            extra = set(reference) - {"id", "name"}
            if extra:
                problems.append(f"{name}: credential reference carries {sorted(extra)}")
        for label in _labels_compared(node):
            if label not in LABELS:
                problems.append(f"{name}: label {label!r} is not a state in factory/labels.json")
        if node.get("type") == HTTP_NODE:
            problems += _http_problems(node)
        if node.get("type") == OLLAMA_NODE:
            problems += _model_problems(node)
        if node.get("type") == CHAIN_NODE and name not in known_prompts:
            problems.append(f"{name}: its prompt is not a file in factory/prompts/")
        if node.get("type") != GITHUB_NODE:
            continue

        parameters = node.get("parameters", {})
        resource, operation = parameters.get("resource"), parameters.get("operation")
        if (resource, operation) in FORBIDDEN_GITHUB or (resource, None) in FORBIDDEN_GITHUB:
            problems.append(f"{name}: the factory never does {resource} {operation}")
        if (resource, operation) == ("pullRequest", "create"):
            if parameters.get("base") != "main":
                problems.append(f"{name}: a pull request goes into main")
            if not str(parameters.get("head", "")).startswith("=issue-{{"):
                problems.append(f"{name}: a pull request comes from a branch issue-N")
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
