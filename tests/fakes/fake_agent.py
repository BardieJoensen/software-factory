"""A fake coding agent for the runner's tests. It stands in for `claude -p`.

Run as `python tests/fakes/fake_agent.py <the flags the runner passes>`. It reads
the prompt from stdin and does what the line `fake-agent-mode: <mode>` in the
prompt says. It never calls a model.

Modes: done, slow-done, question, stuck, hang, deaf, no-change, garbage, crash, env,
leave-child.
"""

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path


def parse_flags() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", action="store_true")
    parser.add_argument("--output-format")
    parser.add_argument("--json-schema")
    parser.add_argument("--model")
    parser.add_argument("--permission-mode")
    parser.add_argument("--allowedTools")
    parser.add_argument("--strict-mcp-config", action="store_true")
    parser.add_argument("--no-session-persistence", action="store_true")
    return parser.parse_args()


def say(verdict: dict) -> None:
    """Print a result the way Claude Code does with --output-format json."""
    result = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": "fake agent finished",
        "structured_output": verdict,
        "total_cost_usd": 0.0123,
        "num_turns": 4,
    }
    print(json.dumps(result))


def write(path: str, text: str) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)


def hang() -> None:
    """Sleep for an hour, with a child that does the same, and say who we are.

    The pids let a test check that the whole process group was stopped. If the
    runner itself dies, give up: nobody is left to stop us.
    """
    child = subprocess.Popen(["sleep", "3600"])
    write("lab/hang.pid", f"{os.getpid()}\n{child.pid}\n")
    parent = os.getppid()
    while os.getppid() == parent:
        time.sleep(0.2)
    os.killpg(os.getpgrp(), signal.SIGTERM)


def deaf() -> None:
    """Hang and ignore SIGTERM, so only SIGKILL stops us. Give up if the runner dies."""
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    write("lab/hang.pid", f"{os.getpid()}\n")
    parent = os.getppid()
    while os.getppid() == parent:
        time.sleep(0.2)


def main() -> int:
    flags = parse_flags()
    if flags.output_format != "json" or not flags.json_schema:
        print("fake agent: needs --output-format json and --json-schema", file=sys.stderr)
        return 3
    json.loads(flags.json_schema)  # the runner must pass a valid JSON string

    prompt = sys.stdin.read()
    found = re.search(r"^fake-agent-mode:\s*(\S+)", prompt, re.MULTILINE)
    mode = found.group(1) if found else "done"

    if mode in ("done", "slow-done"):
        if mode == "slow-done":
            time.sleep(2)
        write("lab/fake_output.txt", prompt)
        say({"verdict": "done", "summary": "wrote lab/fake_output.txt"})
    elif mode == "question":
        write("lab/fake_wip.txt", "work in progress\n")
        say({"verdict": "question", "summary": "half done", "question": "Which format?"})
    elif mode == "stuck":
        say({"verdict": "stuck", "summary": "gave up", "reason": "the tests cannot run"})
    elif mode == "hang":
        hang()
    elif mode == "deaf":
        deaf()
    elif mode == "no-change":
        say({"verdict": "done", "summary": "nothing needed"})
    elif mode == "garbage":
        print("this is not json")
    elif mode == "crash":
        print("fake agent crashed", file=sys.stderr)
        return 1
    elif mode == "leave-child":
        # Finish normally, but leave a process behind in our group.
        child = subprocess.Popen(
            ["sleep", "3600"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        write("lab/child.pid", f"{child.pid}\n")
        say({"verdict": "done", "summary": "left a child behind"})
    elif mode == "env":
        write("lab/agent-env.json", json.dumps(dict(os.environ)))
        say({"verdict": "done", "summary": "dumped the environment"})
    else:
        print(f"fake agent: unknown mode {mode}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
