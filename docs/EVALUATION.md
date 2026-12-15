# Evaluation: the tasks the factory ran

Every task that went through the live factory, filled in as it ends. The brief asks for at least four tasks, two of them on the factory itself (D013). A task counts when it went from an issue to a merged or closed pull request through the factory, with no hand-started agent.

| # | Issue | What it asked for | Path through the states | Pull request | Outcome | Agent cost and turns | What it taught |
|---|---|---|---|---|---|---|---|

## What the numbers say

The runner's record, summed per task: `scripts/factory-metrics.sh --out docs/METRICS.md`.

Filled in after the fourth task: how many tasks ended `Done` on the first run, how many needed a question, a send-back or a retry, what a task cost, and where the specification or the agent fell short.

## The prompt of the AI step

Measured before the live run on 13 rough tasks, two models: `factory/prompts/eval/results/`. What the live tasks add to that measurement goes here.
