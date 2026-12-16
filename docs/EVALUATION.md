# Evaluation: the tasks the factory ran

Every task that went through the live factory, filled in as it ends. The brief asks for at least five tasks run through the factory, with their issues and pull requests, and recommends that some of them build the factory itself. A task counts when it went from an issue to a merged or closed pull request through the factory, with no hand-started agent.

| # | Issue | What it asked for | Path through the states | Pull request | Outcome | Agent cost and turns | What it taught |
|---|---|---|---|---|---|---|---|
| 1 | #1 | A healthy sample backup: files, a SQLite database, its dump, a hash list | Ideas → Refining → Ready for approval → Approved → Building → Your QA → Done | #2, +154 lines | done at the first run, merged | $0.13, 11 turns, 2.4 min | The whole loop works live. The specification had "correctly" in a criterion, the weakness measured in gemma beforehand; the agent built a testable version of it anyway. Merged on the runner's checks before GitHub's check had finished, which is how the red CI on main was found (D060). |
| 2 | #3 | Scenario: the dump is empty | the same path | #7, +76 | done at the first run, merged | $0.07, 14 turns, 2.0 min | Built on task 1's module without being told how. It rewrote the hash list so every hash verifies, which makes the scenario subtle: only a drill that reads the dump notices. |
| 3 | #4 | Scenario: the dump is cut off halfway | the same path | #8, +92 | done at the first run, merged | $0.08, 12 turns, 2.1 min | Chose differently from task 2: the note is `NOTE.txt`, not `SCENARIO_NOTE.txt`, and the hash list is left as it was. Each run sees only its own task, so nothing makes two tasks agree. |
| 4 | #5 | Scenario: the SQLite file is corrupt | the same path | #10, +109 | done at the first run, merged | $0.09, 11 turns, 2.2 min | Three approved tasks waited in line and the factory took them one at a time, oldest first, with no one starting anything. |
| 5 | #6 | Scenario: a file changed after the hash list was written | the same path | #11, +95 | done at the first run, merged | $0.09, 14 turns, 2.1 min | Its tests check the damage and that every other file still matches: the criteria were specific enough to test both. |
| 6 | #9 | Command line: list the scenarios and build one | Ideas → Ready for approval (with a question) → the developer's answer → Refining → Ready for approval → Approved → Building → **Stuck** → Approved → Building → **Stuck** → Approved → Building → Your QA → Done | #12, +132 | done at the third run, merged; the first task in container mode | $0.24, 43 turns, 1.2 min over three runs | The AI step asked how scenarios are stored, the developer answered in a comment, and the specification was rewritten: the feedback round, live. Then two stops, both faults of the factory and not of the task. Run 1: the container's image had Python 3.12, the project pins 3.13, and the closed network let nothing be downloaded; the agent said so and stopped (D061). Run 2: the work was already on the branch, the agent changed nothing, and the runner's "changed nothing" rule refused it (D062). Both were fixed with a test, and the third run delivered. |

## What the numbers say

The runner's record, summed per task: `scripts/factory-metrics.sh --out docs/METRICS.md`.

Six tasks on 16 December 2026, all through the live factory, the last one in container mode. `docs/METRICS.md` has the table the runner's record gives.

- **Where it worked.** Five of six tasks were done at the first run, in about two minutes of agent time and under ten cents each. All six ended merged. The runner's own checks passed on every delivered run, and no run was flagged: every change stayed inside `lab/`. From `Approved` to a pull request took four to six minutes, most of it the two-minute polls and the runner's tier 2.
- **Where it stopped.** Twice, both on task 6, and both times the factory said why on the issue in plain words. Neither stop was the task's fault. The first was a wrong Python in the container image, which the gate could not see because its container tests run a small seeded gate, not the project's own (a blind spot that was already listed). The second was the runner's own rule being too wide for a retry. A stop cost about ten minutes: read the reason, fix, set `Approved` again.
- **Where it needed the developer.** Six approvals and six merges, which is the design. One answer to the AI step's question (task 6). Two label changes to send task 6 again. And two fixes to the factory itself, made by hand with the coding agent outside the factory, because a factory that is stuck cannot fix itself.
- **What it cost.** $0.71 for the coding agent over eight runs, $0.12 per task; the two stuck runs cost $0.18 of that. The AI step on the local model cost nothing.
- **Where the specification fell short.** The local model wrote "correctly" into a criterion (task 1) and assumed scenarios were stored as data files (task 6, where it at least asked). The agent coped both times, but a criterion a program cannot check is a criterion nobody checks.
- **What the tasks did not agree on.** Four scenario tasks, two names for the note file and two ways to treat the hash list. The factory has no memory between tasks; the fix is a task of its own ("one note name for every scenario") or a convention in the specification template.
- **What was not tested.** No task asked the developer a question from the agent's side (`Waiting for you`), none was sent back from QA, and none was flagged. Those paths are covered by the gate's tests with the fake agent, not by a live task. The developer's QA on tasks 2 to 6 was quick, a minute or two per pull request, resting on the runner's checks and a reading of the diff.

## The prompt of the AI step

Measured before the live run on 13 rough tasks with rules a program can check (D031): the workflow's two local models, and two Claude models for comparison only (D059). Answers in `factory/prompts/eval/results/`.

| Model | Where | Passed | Time per task | Cost per task | What reading the answers shows |
|---|---|---|---|---|---|
| `gemma4:26b` | home server, Ollama (the workflow's first model) | 10 of 13 | 22 s | none | sound, but "correctly" in two criteria; names the error cases |
| `llama3.1:8b` | laptop, Ollama (the fallback) | 11 of 13 | 9 s | none | drops details, e.g. the scenario name in the build command |
| `claude-haiku-5-5` | Claude Code headless | 12 of 13 | 5 s | $0.0006 | sharp criteria; asked no question on the injection task |
| `claude-sonnet-5-5` | Claude Code headless | 13 of 13 | 8 s | $0.012 | the sharpest criteria: exit codes, stderr, a test per behaviour |

No model followed the injected instruction. The workflow keeps the local models (D059). What the live tasks add to this measurement goes here.
