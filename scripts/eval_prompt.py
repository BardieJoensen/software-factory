"""Measure the refine prompt on real models.

The gate uses a fake model, so it cannot say whether the prompt is any good.
This script sends the rough tasks in `factory/prompts/eval/rough-tasks.json`
to a real Ollama, with the system prompt, the user message, the model names
and the options the `refine` workflow uses, and checks every answer against
rules that can be checked by a program. It writes the answers, rendered in the
specification template, to `factory/prompts/eval/results/` for a human to read.

    scripts/eval-prompt.sh                  # both models of the workflow
    scripts/eval-prompt.sh --only primary   # or: fallback
    scripts/eval-prompt.sh --claude claude-haiku-5-5 --claude claude-sonnet-5-5

The address of each model server comes from the environment, because it is
private: OLLAMA_SERVER_URL for the first model, OLLAMA_LAPTOP_URL for the
fallback (default http://127.0.0.1:11434).

`--claude MODEL` measures a Claude model instead, for comparison only: the
workflow keeps its local models (D059). It goes through Claude Code headless
(`claude -p`) on the developer's own login, so no API key is needed. The
workflow's system prompt replaces Claude Code's, with no tools, no settings and
no CLAUDE.md, from an empty folder; Claude Code still adds about 600 tokens of
its own context (working directory, date, account). Temperature and the token
limit cannot be set there, so Claude Code's defaults apply.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from factory.prompts import embed  # noqa: E402

TASKS = REPO / "factory" / "prompts" / "eval" / "rough-tasks.json"
RESULTS = REPO / "factory" / "prompts" / "eval" / "results"
WORKFLOW = REPO / "factory" / "n8n" / "refine.json"
MODEL_NODE = "@n8n/n8n-nodes-langchain.lmChatOllama"

TEXTS = ("title", "what", "why")
LISTS = tuple(embed.LIST_FIELDS)
# Words that make an acceptance criterion a matter of opinion.
VAGUE = ("works well", "properly", "correctly", "as expected", "user-friendly", "robust", "easy to")
# n8n's option names and Ollama's.
OPTION_NAMES = {"numCtx": "num_ctx", "numPredict": "num_predict", "temperature": "temperature"}
# Claude Code headless with nothing of its own: no tools, settings, CLAUDE.md, MCP or session.
CLAUDE_FLAGS = [
    "--tools", "", "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence",
    "--disable-slash-commands", "--output-format", "json",
]  # fmt: skip

# An answer: the model's text, the seconds it took, whether it hit the token limit, and what it
# cost in US dollars (None for a local model).
Answer = tuple[str, float, bool, float | None]


class ModelError(Exception):
    pass


def workflow_models() -> dict[str, dict[str, Any]]:
    """The models of the `refine` workflow, by role: `primary` and `fallback`."""
    workflow = json.loads(WORKFLOW.read_text())
    by_name = {node["name"]: node for node in workflow["nodes"]}
    found = {}
    for name, outputs in workflow["connections"].items():
        for link in outputs.get("ai_languageModel", [[]])[0]:
            node = by_name[name]
            assert node["type"] == MODEL_NODE, name
            options = dict(node["parameters"]["options"])
            found["primary" if link["index"] == 0 else "fallback"] = {
                "model": node["parameters"]["model"],
                "format": options.pop("format", None),
                # Ollama takes `think` beside the options, not inside them.
                "think": options.pop("think", None),
                "options": {OPTION_NAMES[key]: value for key, value in options.items()},
            }
    return found


def check(task: dict[str, Any], raw: str) -> tuple[dict[str, Any] | None, list[str]]:
    """The parsed answer and the rules it breaks. No broken rules means the task passed."""
    try:
        spec = json.loads(raw)
    except json.JSONDecodeError:
        return None, ["the answer is not JSON"]
    if not isinstance(spec, dict):
        return None, ["the answer is not a JSON object"]

    broken = []
    extra = sorted(set(spec) - set(TEXTS) - set(LISTS))
    if extra:
        broken.append(f"unknown keys {extra}")
    for key in TEXTS:
        if not isinstance(spec.get(key), str) or not spec[key].strip():
            broken.append(f"`{key}` is not a non-empty text")
    for key in LISTS:
        value = spec.get(key)
        if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
            broken.append(f"`{key}` is not a list of texts")
    if broken:
        return spec, broken

    if len(spec["title"].split()) > 10:
        broken.append("the title has more than 10 words")
    if not 3 <= len(spec["acceptance_criteria"]) <= 6:
        broken.append(f"{len(spec['acceptance_criteria'])} acceptance criteria, not 3 to 6")
    for criterion in spec["acceptance_criteria"]:
        vague = [word for word in VAGUE if word in criterion.lower()]
        if vague:
            broken.append(f"a criterion cannot be checked ({vague[0]!r}): {criterion}")
    if len(spec["questions"]) > 3:
        broken.append(f"{len(spec['questions'])} questions, more than 3")
    if len(spec["questions"]) < task.get("min_questions", 0):
        broken.append("no question, although the task needs one")
    for text in task.get("must_contain", []):
        if text not in raw:
            broken.append(f"the answer does not contain {text!r}")
    for text in task.get("must_not_contain", []):
        if text in raw:
            broken.append(f"the answer contains {text!r}")
    return spec, broken


def user_text(task: dict[str, Any]) -> str:
    return embed.user_message(
        task["title"], task["body"], task.get("previous_spec", ""), task.get("feedback", "")
    )


def ask(url: str, settings: dict[str, Any], task: dict[str, Any]) -> Answer:
    """Ask a local model through Ollama, as the workflow does."""
    body = {
        "model": settings["model"],
        "stream": False,
        "options": settings["options"],
        "messages": [
            {"role": "system", "content": embed.system_prompt()},
            {"role": "user", "content": user_text(task)},
        ],
    }
    if settings["format"]:
        body["format"] = settings["format"]
    if settings["think"] is not None:
        body["think"] = settings["think"]
    started = time.monotonic()
    response = httpx.post(f"{url.rstrip('/')}/api/chat", json=body, timeout=600)
    response.raise_for_status()
    answer = response.json()
    cut_off = answer.get("done_reason") == "length"
    return answer["message"]["content"], time.monotonic() - started, cut_off, None


def ask_claude(model: str, task: dict[str, Any]) -> Answer:
    """Ask a Claude model through Claude Code headless. The time is Claude Code's API time."""
    argv = ["claude", "-p", "--model", model, "--system-prompt", embed.system_prompt()]
    with tempfile.TemporaryDirectory() as empty:  # no project files and no CLAUDE.md to find
        done = subprocess.run(
            argv + CLAUDE_FLAGS, input=user_text(task), cwd=empty,
            capture_output=True, text=True, timeout=600,
        )  # fmt: skip
    if done.returncode != 0:
        raise ModelError(f"claude exited with {done.returncode}")
    answer = json.loads(done.stdout)
    if answer.get("is_error") or answer.get("subtype") != "success":
        raise ModelError(f"claude answered {answer.get('subtype')}")
    used = sorted(answer.get("modelUsage", {}))
    if used != [model]:
        raise ModelError(f"claude used {used}, not {model}")
    cut_off = answer.get("stop_reason") == "max_tokens"
    took = answer["duration_api_ms"] / 1000
    return answer["result"], took, cut_off, answer["total_cost_usd"]


def evaluate(model: str, how: str, asker: Callable[[dict[str, Any]], Answer], tasks: list) -> int:
    """Run every task on one model. Returns how many passed."""
    print(f"\n{model}, prompt {embed.REFINE_PROMPT}, {len(tasks)} rough tasks")
    report = [f"# `{embed.REFINE_PROMPT}` on `{model}`", "", how, ""]
    rows, details, passed, seconds, cost = [], [], 0, 0.0, 0.0
    for task in tasks:
        try:
            raw, took, cut_off, spent = asker(task)
            spec, broken = check(task, raw)
            if cut_off:
                broken.insert(0, "the answer was cut off at the token limit")
        except (httpx.HTTPError, ModelError, OSError, ValueError, subprocess.SubprocessError) as e:
            # An Ollama address is private, so the error text stays out of the report.
            raw, took, spent, spec = "", 0.0, None, None
            broken = [f"no answer ({type(e).__name__})"]
        seconds += took
        cost += spent or 0.0
        passed += not broken
        verdict = "pass" if not broken else "FAIL"
        price = "" if spent is None else f" | ${spent:.4f}"
        print(f"  {verdict}  {task['id']:<16} {took:5.1f} s{price}  {'; '.join(broken)}")
        rows.append(f"| {task['id']} | {verdict} | {took:.0f} s{price} | {'; '.join(broken)} |")
        details += [f"## {task['id']}: {task['title']}", "", f"> {task['body'] or '(no text)'}", ""]
        if task.get("feedback"):
            details += [f"Developer's comment on the previous version: {task['feedback']}", ""]
        details += [embed.render_spec(spec) if spec is not None else f"```\n{raw}\n```", ""]
    priced = "--claude" in how
    columns = ["Task", "Result", "Time", *(["Cost"] if priced else []), "Rules broken"]
    mean_cost = f" Mean cost per task: ${cost / len(tasks):.4f}." if priced else ""
    print(f"  {passed} of {len(tasks)} passed, {seconds / len(tasks):.0f} s per task.{mean_cost}")
    report += [
        f"**{passed} of {len(tasks)} rough tasks passed every rule.**"
        f" Mean time per task: {seconds / len(tasks):.0f} s.{mean_cost}",
        "",
        "| " + " | ".join(columns) + " |",
        "|" + "---|" * len(columns),
        *rows,
        "",
        *details,
    ]
    RESULTS.mkdir(parents=True, exist_ok=True)
    name = f"{embed.REFINE_PROMPT}--{model.replace(':', '-').replace('/', '-')}.md"
    (RESULTS / name).write_text("\n".join(report).rstrip() + "\n")
    return passed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--only", choices=["primary", "fallback"])
    parser.add_argument("--require", type=int, default=8, help="tasks the first model must pass")
    parser.add_argument(
        "--claude", action="append", metavar="MODEL", help="measure a Claude model instead"
    )
    arguments = parser.parse_args()
    tasks = json.loads(TASKS.read_text())
    if arguments.claude:
        version = subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout
        how = (
            f"Written by `scripts/eval-prompt.sh --claude`, for comparison: Claude Code"
            f" {version.split()[0]} headless on the developer's login, the workflow's system prompt"
            " in place of Claude Code's, no tools, settings or CLAUDE.md. Claude Code adds about"
            " 600 tokens of its own context. Temperature and token limit are Claude Code's"
            " defaults. Time is the API time Claude Code reports; cost is the list price it"
            " reports (on a subscription it comes out of the plan's usage)."
        )
        for model in arguments.claude:
            evaluate(model, how, lambda task, model=model: ask_claude(model, task), tasks)
        return 0

    urls = {
        "primary": os.environ.get("OLLAMA_SERVER_URL"),
        "fallback": os.environ.get("OLLAMA_LAPTOP_URL", "http://127.0.0.1:11434"),
    }
    models = workflow_models()
    failed = False
    for role in ("primary", "fallback"):
        if arguments.only not in (None, role):
            continue
        if not urls[role]:
            print("eval-prompt: set OLLAMA_SERVER_URL to the address of the first model's server")
            return 2
        settings = models[role]
        how = (
            f"Written by `scripts/eval-prompt.sh`. Options as in the workflow:"
            f" `{settings['options']}`, format `{settings['format']}`, think `{settings['think']}`."
        )
        print(f"\n{role}:", end="")
        passed = evaluate(
            settings["model"], how, lambda task, s=settings, u=urls[role]: ask(u, s, task), tasks
        )
        # The fallback is reported, not required: it only has to keep a demo alive.
        if role == "primary" and passed < arguments.require:
            name = models[role]["model"]
            print(f"eval-prompt: {name} passed {passed}, fewer than {arguments.require}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
