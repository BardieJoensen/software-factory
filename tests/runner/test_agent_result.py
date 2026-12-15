"""Tier 2: what the runner makes of the agent's output. No process, no network."""

import json

import pytest

from factory.runner.agent import command, read_result
from factory.runner.config import Config


def output(**fields) -> str:
    base = {"type": "result", "subtype": "success", "is_error": False, "result": ""}
    return json.dumps({**base, "total_cost_usd": 0.5, "num_turns": 7, **fields})


def test_the_verdict_comes_from_structured_output() -> None:
    result = read_result(output(structured_output={"verdict": "done", "summary": "ok"}), 0)
    assert (result.verdict, result.summary) == ("done", "ok")
    assert (result.cost_usd, result.turns) == (0.5, 7)


def test_the_verdict_falls_back_to_the_result_text() -> None:
    text = json.dumps({"verdict": "question", "summary": "s", "question": "Which?"})
    result = read_result(output(result=text), 0)
    assert (result.verdict, result.question) == ("question", "Which?")


@pytest.mark.parametrize(
    ("stdout", "code", "word"),
    [
        ("not json", 0, "not JSON"),
        ("[1, 2]", 0, "not a JSON object"),
        (output(structured_output={"verdict": "done", "summary": "ok"}), 1, "exit code 1"),
        (output(is_error=True, result="API down"), 0, "API down"),
        (output(result="plain words"), 0, "no verdict"),
        (output(structured_output={"verdict": "maybe", "summary": "s"}), 0, "verdict"),
        (output(structured_output={"verdict": "done"}), 0, "summary"),
        (output(structured_output={"verdict": "done", "summary": 3}), 0, "summary"),
        (output(structured_output={"verdict": "done", "summary": "s", "extra": 1}), 0, "extra"),
        (output(structured_output={"verdict": "question", "summary": "s"}), 0, "question"),
        (
            output(structured_output={"verdict": "question", "summary": "s", "question": " "}),
            0,
            "question",
        ),
    ],
)
def test_output_that_is_not_a_valid_verdict_is_stuck(stdout: str, code: int, word: str) -> None:
    result = read_result(stdout, code)
    assert result.verdict == "stuck"
    assert word in result.reason


def test_cost_and_turns_are_kept_even_when_the_run_failed() -> None:
    result = read_result(output(is_error=True, result="boom"), 0)
    assert (result.verdict, result.cost_usd, result.turns) == ("stuck", 0.5, 7)


def test_a_stuck_verdict_without_a_reason_still_has_one() -> None:
    result = read_result(output(structured_output={"verdict": "stuck", "summary": "gave up"}), 0)
    assert (result.verdict, result.reason) == ("stuck", "gave up")


def test_the_agent_is_restricted_to_its_checkout() -> None:
    config = Config.from_env(
        {"FACTORY_OWNER": "o", "RUNNER_SECRET": "s", "RUNNER_REMOTE": "r", "RUNNER_HOME": "/h"}
    )
    argv = command(config)
    # Confines the file tools to the checkout, ignores settings files the agent could
    # write there, and refuses edits to git and settings files without a person.
    assert "--restricted" in argv, "the agent is not started with --restricted"
    assert argv[argv.index("--tools") + 1] == "Read,Edit,Write,Glob,Grep,Bash"
    assert "Bash(uv run pytest:*)" in argv[argv.index("--allowedTools") + 1]
    assert argv[argv.index("--permission-mode") + 1] == "acceptEdits"
