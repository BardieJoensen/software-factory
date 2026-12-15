"""The agent's prompt: the versioned file in factory/prompts/, filled in for one task."""

import re
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "prompts" / "agent-task-v1.md"


def render_prompt(issue: int, title: str, spec: str, comments: list[dict[str, str]]) -> str:
    """Fill in the template. `comments` are the owner's, already filtered."""
    shown = "\n\n".join(f"{c['author']} wrote:\n{c['body']}" for c in comments) or "(none)"
    values = {"issue": str(issue), "title": title, "specification": spec, "comments": shown}
    # One pass, so text inside the specification is never taken for a placeholder.
    return re.sub(r"\{\{(\w+)\}\}", lambda found: values[found.group(1)], TEMPLATE.read_text())
