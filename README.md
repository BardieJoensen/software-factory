# Software factory

A small software factory for one developer. You write a rough idea as a GitHub issue. An AI step in n8n rewrites it into a specification and asks questions. You approve it. A runner starts a coding agent on a branch and checks the work itself, and the factory hands it back as a pull request for your review. You are the only one who approves a task and the only one who merges.

Final project in the course "AI-agenter og automatisering", autumn 2026. What the factory builds lives in `lab/`: a tool that generates deliberately broken backup scenarios, each with a note of what a restore drill should report.

## How it works

```mermaid
flowchart LR
  you([You]) -- "issue, Approved, answers, merge" --> gh[("GitHub: issues are tasks, labels are states, pull requests are results")]
  subgraph laptop["Your laptop"]
    n8n["n8n: refine, start-task, collect-results, track-prs"]
    runner["runner: Python, Flask, SQLite"]
    agent["Claude Code, headless and restricted"]
  end
  n8n -- "polls every 2 minutes; labels, comments, opens pull requests" --> gh
  n8n -- "AI step" --> ollama[("Ollama: gemma4:26b on the home server, llama3.1:8b on the laptop")]
  n8n -- "POST /tasks, GET /results" --> runner
  runner -- "branch issue-N, 30-minute limit" --> agent
  runner -- "pushes issue-N (only the runner holds the push token)" --> gh
```

A task moves through these states, one label at a time:

```mermaid
stateDiagram-v2
  state "Ready for approval" as Ready
  state "Waiting for you" as Waiting
  state "Your QA" as QA
  [*] --> Ideas: you open an issue
  Ideas --> Refining: refine
  Refining --> Ready: specification as a comment
  Ready --> Refining: your comment
  Ready --> Approved: you
  Approved --> Building: start-task, the runner took it
  Building --> QA: done, pull request
  Building --> Waiting: the agent asks
  Building --> Stuck: stuck, or 30 minutes
  Waiting --> Approved: your answer
  Stuck --> Approved: you retry
  QA --> Approved: you send it back
  QA --> Done: you merge
  Done --> [*]
```

## Where to find each part

| The brief asks for | Here |
|---|---|
| The n8n workflows | `factory/n8n/`: `refine.json` (the AI step), `start-task.json`, `collect-results.json`, `track-prs.json` |
| The runner | `factory/runner/`, started with `scripts/runner.sh` |
| The specification template | `factory/prompts/spec-template.md` |
| The prompt of the AI step | `factory/prompts/refine-v1.system.md` and `refine-v1.user.md`, measured on 13 rough tasks in `factory/prompts/eval/` |
| The coding agent's prompt | `factory/prompts/agent-task-v2.md`, with its verdict schema in `factory/runner/verdict.schema.json` |
| The architecture | the diagrams above; the reasons in `docs/BLUEPRINT.md` and `docs/DECISIONS.md` |
| The tasks run through the factory | Six, on 16 December 2026: issues #1, #3, #4, #5, #6 and #9, with pull requests #2, #7, #8, #10, #11 and #12. `docs/EVALUATION.md` has every task with its issue, pull request and outcome, and `docs/METRICS.md` the runner's numbers |

## How it is checked

`scripts/gate.sh` runs three tiers on every change. Tier 1 is static: lint, and rules for the workflow JSON that a reviewer cannot be trusted to spot (only the owner's issues, labels that are states, no secrets, the HTTP Request node held to a read on GitHub or a call to the runner). Tier 2 runs the runner against a local git remote and a fake agent. Tier 3 imports the workflow files into a throwaway n8n and runs them against a fake GitHub, a fake model and the real runner. `scripts/gate-selftest.sh` plants known defects and requires the gate to catch each one. Both run in CI. `docs/GATE.md` lists what the gate catches and what it is blind to.

## Run it yourself

`docs/SETUP.md`: two GitHub tokens, the runner's settings, one firewall rule, and importing the credentials and workflows into n8n.

## The rest of the documentation

- `docs/BLUEPRINT.md`: what is built and why, the constraints, the trust boundaries
- `docs/QUEUE.md`: the build plan, slice by slice, each criterion with the test that proves it
- `docs/DECISIONS.md`: every choice, marked as the developer's or the agent's
- `docs/GATE.md`: the checks, the planted defects and the known blind spots
- `factory/prompts/README.md`: why the specification template and the prompts look the way they do
