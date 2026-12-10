"""Measure the refine prompt on real models.

The gate uses a fake model, so it cannot say whether the prompt is any good.
This script sends the rough tasks in `factory/prompts/eval/rough-tasks.json`
to a real Ollama, with the system prompt, the user message, the model names
and the options the `refine` workflow uses, and checks every answer against
rules that can be checked by a program. It writes the answers, rendered in the
specification template, to `factory/prompts/eval/results/` for a human to read.

    scripts/eval-prompt.sh                  # both models of the workflow
    scripts/eval-prompt.sh --only primary   # or: fallback

The address of each model server comes from the environment, because it is
private: OLLAMA_SERVER_URL for the first model, OLLAMA_LAPTOP_URL for the
fallback (default http://127.0.0.1:11434).
"""

import argparse
import json
import os
import sys
import time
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


def ask(url: str, settings: dict[str, Any], task: dict[str, Any]) -> tuple[str, float, bool]:
    """The model's answer, the seconds it took, and whether it hit the token limit."""
    body = {
        "model": settings["model"],
        "stream": False,
        "options": settings["options"],
        "messages": [
            {"role": "system", "content": embed.system_prompt()},
            {
                "role": "user",
                "content": embed.user_message(
                    task["title"],
                    task["body"],
                    task.get("previous_spec", ""),
                    task.get("feedback", ""),
                ),
            },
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
    return answer["message"]["content"], time.monotonic() - started, cut_off


def evaluate(role: str, url: str, settings: dict[str, Any], tasks: list[dict[str, Any]]) -> int:
    """Run every task on one model. Returns how many passed."""
    model = settings["model"]
    print(f"\n{role}: {model}, prompt {embed.REFINE_PROMPT}, {len(tasks)} rough tasks")
    report = [
        f"# `{embed.REFINE_PROMPT}` on `{model}`",
        "",
        f"Written by `scripts/eval-prompt.sh`. Options as in the workflow: `{settings['options']}`,"
        f" format `{settings['format']}`, think `{settings['think']}`.",
        "",
    ]
    rows, details, passed, seconds = [], [], 0, 0.0
    for task in tasks:
        try:
            raw, took, cut_off = ask(url, settings, task)
            spec, broken = check(task, raw)
            if cut_off:
                broken.insert(0, "the answer was cut off at the token limit")
        except httpx.HTTPError as error:
            # The address is private, so the error text stays out of the report.
            raw, took, spec, broken = "", 0.0, None, [f"no answer ({type(error).__name__})"]
        seconds += took
        passed += not broken
        verdict = "pass" if not broken else "FAIL"
        print(f"  {verdict}  {task['id']:<16} {took:5.1f} s  {'; '.join(broken)}")
        rows.append(f"| {task['id']} | {verdict} | {took:.0f} s | {'; '.join(broken) or ''} |")
        details += [f"## {task['id']}: {task['title']}", "", f"> {task['body'] or '(no text)'}", ""]
        if task.get("feedback"):
            details += [f"Developer's comment on the previous version: {task['feedback']}", ""]
        details += [embed.render_spec(spec) if spec is not None else f"```\n{raw}\n```", ""]
    print(f"  {passed} of {len(tasks)} passed, {seconds / len(tasks):.0f} s per task")
    report += [
        f"**{passed} of {len(tasks)} rough tasks passed every rule.**"
        f" Mean time per task: {seconds / len(tasks):.0f} s.",
        "",
        "| Task | Result | Time | Rules broken |",
        "|---|---|---|---|",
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
    arguments = parser.parse_args()

    urls = {
        "primary": os.environ.get("OLLAMA_SERVER_URL"),
        "fallback": os.environ.get("OLLAMA_LAPTOP_URL", "http://127.0.0.1:11434"),
    }
    tasks = json.loads(TASKS.read_text())
    models = workflow_models()
    failed = False
    for role in ("primary", "fallback"):
        if arguments.only not in (None, role):
            continue
        if not urls[role]:
            print("eval-prompt: set OLLAMA_SERVER_URL to the address of the first model's server")
            return 2
        passed = evaluate(role, urls[role], models[role], tasks)
        # The fallback is reported, not required: it only has to keep a demo alive.
        if role == "primary" and passed < arguments.require:
            name = models[role]["model"]
            print(f"eval-prompt: {name} passed {passed}, fewer than {arguments.require}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
