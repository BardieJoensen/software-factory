# Evaluation: the tasks the factory ran

Every task that went through the live factory, filled in as it ends. The brief asks for at least five tasks run through the factory, with their issues and pull requests, and recommends that some of them build the factory itself. A task counts when it went from an issue to a merged or closed pull request through the factory, with no hand-started agent.

| # | Issue | What it asked for | Path through the states | Pull request | Outcome | Agent cost and turns | What it taught |
|---|---|---|---|---|---|---|---|

## What the numbers say

The runner's record, summed per task: `scripts/factory-metrics.sh --out docs/METRICS.md`.

Filled in after the fifth task: how many tasks ended `Done` on the first run, how many needed a question, a send-back or a retry, what a task cost, and where the specification or the agent fell short.

## The prompt of the AI step

Measured before the live run on 13 rough tasks with rules a program can check (D031): the workflow's two local models, and two Claude models for comparison only (D059). Answers in `factory/prompts/eval/results/`.

| Model | Where | Passed | Time per task | Cost per task | What reading the answers shows |
|---|---|---|---|---|---|
| `gemma4:26b` | home server, Ollama (the workflow's first model) | 10 of 13 | 22 s | none | sound, but "correctly" in two criteria; names the error cases |
| `llama3.1:8b` | laptop, Ollama (the fallback) | 11 of 13 | 9 s | none | drops details, e.g. the scenario name in the build command |
| `claude-haiku-5-5` | Claude Code headless | 12 of 13 | 5 s | $0.0006 | sharp criteria; asked no question on the injection task |
| `claude-sonnet-5-5` | Claude Code headless | 13 of 13 | 8 s | $0.012 | the sharpest criteria: exit codes, stderr, a test per behaviour |

No model followed the injected instruction. The workflow keeps the local models (D059). What the live tasks add to this measurement goes here.
