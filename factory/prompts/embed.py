"""The prompt files are the source; the workflow JSON carries a copy.

n8n cannot read a file from the repository, so the system prompt, the user
message and the specification template are written into the workflow by this
module. The lint fails when the copy in the workflow differs from the files.

    uv run python -m factory.prompts.embed          # write the copies
    uv run python -m factory.prompts.embed --check  # exit 1 if a copy is out of date

The same module renders the user message and the specification in Python, for
`scripts/eval-prompt.sh` and for the tests, so the model is evaluated on the
text n8n sends and the tests know the comment n8n should post.
"""

import json
import re
import sys
from pathlib import Path
from typing import Any

PROMPTS = Path(__file__).resolve().parent
WORKFLOWS = PROMPTS.parent / "n8n"

REFINE_PROMPT = "refine-v1"
SPEC_TEMPLATE = "spec-template.md"

# Fields of the model's answer that are lists, and how many items the comment shows.
LIST_FIELDS: dict[str, int | None] = {
    "constraints": None,
    "acceptance_criteria": None,
    "out_of_scope": None,
    "assumptions": None,
    "questions": 3,
}
TEXT_FIELDS = ("title", "what", "why")
EMPTY_LIST = "None."

# What the user message says when the task has no earlier round.
USER_DEFAULTS = {
    "previous_spec": "(none: this is the first version)",
    "feedback": "(none)",
}
# The node whose item holds the fields of the user message.
TASK_NODE = "Task for the model"

PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
# The JavaScript twins of `_items` and `_text`. The model can answer with a list or a
# number where text was asked for, and both renderings must then write the same thing.
JS_KEEP = 'v => typeof v === "string" ? v.trim() !== "" : v != null'
JS_TEXT = 'v => v == null ? "" : typeof v === "string" ? v.trim() : JSON.stringify(v)'


def system_prompt(name: str = REFINE_PROMPT) -> str:
    text = (PROMPTS / f"{name}.system.md").read_text().strip()
    assert not text.startswith("="), "n8n would read the prompt as an expression"
    return text


def _user_template(name: str = REFINE_PROMPT) -> str:
    return (PROMPTS / f"{name}.user.md").read_text().strip()


def _spec_template() -> list[str]:
    return (PROMPTS / SPEC_TEMPLATE).read_text().strip().splitlines()


def _compact(value: Any) -> str:
    """A value that is not text, written the way JavaScript's JSON.stringify writes it."""
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _text(value: Any) -> str:
    if value is None:
        return ""
    return value.strip() if isinstance(value, str) else _compact(value)


def _items(value: Any, limit: int | None) -> list[str]:
    """The model's list as strings. One value counts as a list of one."""
    if value is None:
        values = []
    elif isinstance(value, list):
        values = value
    else:
        values = [value]
    # A blank item would be posted as an empty bullet.
    kept = [v for v in values if (v.strip() != "" if isinstance(v, str) else v is not None)]
    shown = kept if limit is None else kept[:limit]
    return [v if isinstance(v, str) else _compact(v) for v in shown]


def user_message(title: str, body: str, previous_spec: str = "", feedback: str = "") -> str:
    """The user message for one task, as n8n builds it."""
    values = {
        "title": title,
        "body": body,
        "previous_spec": previous_spec or USER_DEFAULTS["previous_spec"],
        "feedback": feedback or USER_DEFAULTS["feedback"],
    }
    return PLACEHOLDER.sub(lambda match: values[match.group(1)], _user_template())


def render_spec(spec: dict[str, Any]) -> str:
    """The specification comment for one answer from the model, as n8n renders it."""
    lines: list[str] = []
    for line in _spec_template():
        fields = PLACEHOLDER.findall(line)
        listed = [field for field in fields if field in LIST_FIELDS]
        if listed:
            (field,) = listed
            items = _items(spec.get(field), LIST_FIELDS[field])
            lines += [line.replace(f"{{{field}}}", item) for item in items] or [EMPTY_LIST]
        else:
            lines.append(PLACEHOLDER.sub(lambda match: _text(spec.get(match.group(1))), line))
    return "\n".join(lines)


def _js(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _concat(template: str, value_of) -> str:
    """A JavaScript expression for `template` with each placeholder replaced by a value."""
    parts = []
    position = 0
    for match in PLACEHOLDER.finditer(template):
        if match.start() > position:
            parts.append(_js(template[position : match.start()]))
        parts.append(value_of(match.group(1)))
        position = match.end()
    if position < len(template):
        parts.append(_js(template[position:]))
    return " + ".join(parts) if parts else '""'


def user_expression(name: str = REFINE_PROMPT) -> str:
    """The n8n expression that builds the user message from the task's fields."""

    def value_of(field: str) -> str:
        value = f"$({_js(TASK_NODE)}).item.json.{field}"
        if field in USER_DEFAULTS:
            return f"({value} || {_js(USER_DEFAULTS[field])})"
        return f'String({value} ?? "")'

    return "={{ " + _concat(_user_template(name), value_of) + " }}"


def spec_expression() -> str:
    """The n8n expression that renders the specification comment from `$json.spec`."""
    segments = []
    for line in _spec_template():
        fields = PLACEHOLDER.findall(line)
        unknown = [f for f in fields if f not in LIST_FIELDS and f not in TEXT_FIELDS]
        assert not unknown, f"{SPEC_TEMPLATE} names unknown fields: {unknown}"
        listed = [field for field in fields if field in LIST_FIELDS]
        if listed:
            (field,) = listed
            limit = LIST_FIELDS[field]
            cut = f".slice(0, {limit})" if limit is not None else ""
            item = '(typeof v === "string" ? v : JSON.stringify(v))'
            mapped = (
                f"[].concat($json.spec.{field} ?? []).filter({JS_KEEP}){cut}"
                f".map(v => {_concat(line, lambda _f, item=item: item)})"
            )
            segments.append(f"({mapped}.length ? {mapped} : [{_js(EMPTY_LIST)}])")
        else:
            segments.append(_concat(line, lambda f: f"({JS_TEXT})($json.spec.{f})"))
    return "={{ [" + ", ".join(segments) + '].flat().join("\\n") }}'


def _targets() -> dict[str, list[tuple[str, list[str | int], Any]]]:
    """Per workflow file: (node name, path inside the node, the value that belongs there)."""
    # The whole list of messages, so a second message cannot ride along with the file's text.
    system = {"type": "SystemMessagePromptTemplate", "message": system_prompt()}
    return {
        "refine.json": [
            ("Write the specification", ["parameters", "messages"], {"messageValues": [system]}),
            ("Write the specification", ["parameters", "promptType"], "define"),
            ("Write the specification", ["parameters", "text"], user_expression()),
            (
                "Specification as a comment",
                ["parameters", "assignments", "assignments", 0, "value"],
                spec_expression(),
            ),
        ]
    }


def _node(workflow: dict[str, Any], name: str) -> dict[str, Any] | None:
    return next((node for node in workflow.get("nodes", []) if node.get("name") == name), None)


def _get(node: Any, path: list[str | int]) -> Any:
    for step in path:
        try:
            node = node[step]
        except (KeyError, IndexError, TypeError):
            return None
    return node


def prompt_nodes(workflow_file: str) -> set[str]:
    """The nodes of a workflow whose prompt comes from the files."""
    return {name for name, _where, _expected in _targets().get(workflow_file, [])}


def problems(path: Path) -> list[str]:
    """Where the workflow's copy of a prompt differs from the files."""
    workflow = json.loads(path.read_text())
    found = []
    for name, where, expected in _targets().get(path.name, []):
        node = _node(workflow, name)
        if node is None:
            found.append(f"{name}: the node that carries a prompt from factory/prompts/ is missing")
        elif _get(node, where) != expected:
            found.append(
                f"{name}: its prompt differs from the files in factory/prompts/; "
                "run `uv run python -m factory.prompts.embed`"
            )
    return found


def write(path: Path) -> bool:
    """Write the prompts into the workflow. True if the file changed."""
    before = path.read_text()
    workflow = json.loads(before)
    for name, where, expected in _targets().get(path.name, []):
        target = _get(_node(workflow, name), where[:-1])
        if target is None:
            raise SystemExit(f"{path.name}: no place for the prompt in node {name!r}")
        target[where[-1]] = expected
    after = json.dumps(workflow, indent=2, ensure_ascii=False) + "\n"
    if after != before:
        path.write_text(after)
    return after != before


def main(arguments: list[str]) -> int:
    check = "--check" in arguments
    failed = False
    for name in _targets():
        path = WORKFLOWS / name
        if check:
            for problem in problems(path):
                print(f"{name}: {problem}")
                failed = True
        elif write(path):
            print(f"{name}: prompts written")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
