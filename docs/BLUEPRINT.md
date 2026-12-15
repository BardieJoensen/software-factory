# Software factory: Blueprint

Status: approved 2026-12-10
<!-- Scope approved by the user on 2026-12-10 (D001–D004). A change of scope or architecture after this is an escalation, not an edit. -->

## What and for whom

A small software factory for one developer. The developer writes a rough idea as a GitHub issue; an AI step in n8n rewrites it into a fixed specification and asks questions; the developer approves; a runner starts a coding agent on a branch; the runner checks the work itself; the result comes back as a pull request the developer reviews. The developer is the only one who approves a task and the only one who merges.

It is the final project in the course "AI-agenter og automatisering" (hand-in Fri 18 Dec 2026 12:00, oral exam 11–14 Jan 2027). "Working" means: a rough issue labelled `Ideas` reaches `Your QA` as a pull request with a real test result, without the developer touching anything except the two control points (`Approved`, and merge or send back), and at least five real tasks have gone through it.

The thing the factory builds lives in `lab/`: a broken-backup lab, a Python tool that generates deliberately broken backup scenarios with a note of what a restore drill should report.

## Non-goals

- Building a coding agent. The factory is the system around one.
- Several tasks or agents at once. One task at a time.
- A GitHub Project board. Labels are the states.
- Tasks from anyone but the repository owner.
- A hosted or always-on service. It runs on the developer's laptop.
- The restic scenario for the lab (needs restic in the agent's environment).
- Neo4j memory and the `search_past_tasks` MCP tool, unless every slice in the queue is done first.

## Constraints

- One public repository holds the factory and, in its own folder, the product. All tasks are issues in it.
- n8n runs in Docker on the laptop and polls GitHub on a schedule; GitHub cannot call the laptop. n8n reaches the runner at `host.docker.internal`.
- Workflows are JSON files in the repository. The developer imports them into the live n8n by hand after review; nothing else writes to the live n8n.
- Laptop GPU has 6 GB; the larger local model runs on the home server over the tailnet. The demo must still work when the server is out of reach.
- The agent stops after 30 minutes. Only the developer sets `Approved` on a new task.
- Deadline in 8 days, shared with two other hand-ins. The report is max 5 pages.
- Python is the language the developer maintains and can explain.

## Architecture

```
You ──issue, labels, comments, merge──▶ GitHub (issues = specs, labels = states, PRs = results)
                                          ▲  polls on a schedule, sets labels, comments, opens PRs
                                          │
                              n8n (orchestrator)  ──▶ Ollama: AI step (refine), AI review
                                          │  HTTP: POST /tasks, GET /results
                                          ▼
                              runner (Python, on the laptop)
                               │ checks out branch issue-N, starts the agent, 30 min limit
                               │ checks the work itself: diff exists, tests pass, flags
                               │ pushes the branch (only the runner holds the push token)
                               ▼
                              coding agent (Claude Code, headless; in a container
                              on a closed network that reaches only the model)
```

Components, named as in the code:

- `factory/n8n/`: workflows `refine`, `start-task`, `collect-results`, `track-prs`, `review-pr`.
- `factory/prompts/`: the specification template and the versioned prompts for the AI step and the AI review.
- `factory/runner/`: the runner. HTTP API, task state, git work, agent start, checks, metrics.
- `factory/agent-image/`, `factory/runner/container.py`, `factory/runner/proxy.py`: the agent's container image, the container commands and the allowlisting proxy (named `factory/sandbox/` in the first plan; D058).
- `lab/`: the product, with its own tests.
- `tests/fakes/`: a fake GitHub API, a fake Ollama and a fake agent, so the whole loop runs in the gate without tokens or a model.

States (labels): `Ideas`, `Refining`, `Ready for approval`, `Approved`, `Building`, `Waiting for you`, `Stuck`, `Your QA`, `Done`, plus `Flagged` on pull requests.

Trust boundaries: issue and comment text is data, never instructions to the factory; only issues and comments written by the owner are acted on (checked in n8n and again in the runner); n8n's token can change issues and pull requests but not code; the runner's token can push branches; the agent holds neither.

## Stack

| Concern | Choice | Decision |
|---|---|---|
| Case | Broken-backup lab in `lab/` | D001 |
| Scope | Basic A and B, runner checks, sandbox, metrics, AI review | D002 |
| Repository | Public `BardieJoensen/software-factory` | D003 |
| Who does what | Agent builds; developer imports workflows, approves, does QA | D004 |
| Coding agent and model | Claude Code headless, Sonnet, verdict as structured output | D005 |
| AI step model | `gemma4:26b` on the server, `llama3.1:8b` on the laptop as fallback | D006 |
| Runner | Python, Flask, one background worker, state in SQLite | D007 |
| Tooling | `uv`, `ruff`, `pytest` | D008 |
| Orchestrator | n8n 2.46.4 (pinned for the gate), GitHub node, schedule triggers | D009 |
| Testing the loop | Disposable n8n in Docker against fakes | D010 |
| Agent credentials | Own config directory and a `setup-token` token, not the developer's login | D011 |
| Tokens | Two fine-grained tokens: n8n (issues, PRs), runner (contents) | D012 |
| Exam notes | Kept outside the repository | D013 |

## Risks and unknowns

- **Workflows cannot be tested without the live n8n.** If a disposable n8n cannot import and execute a workflow against a fake GitHub, the gate has no loop tier and D010 falls. S01 tests it first.
- **The agent's verdict.** The factory depends on a reliable done, question or stuck. S04 tests structured output on real runs; the runner's own checks (S06) are the backstop.
- **Closed network with a subscription login.** The sandbox must reach the model through an allowlisting proxy and nothing else. S07 tests it; if it fails, the fallback is the host run with the narrower permissions of S04, stated honestly in the report.
- **The developer's time at the gates.** Importing workflows, approving and QA are manual by design. Tasks through the live factory start at S03, not at the end.
- **The server out of reach at the exam.** The fallback model is exercised in S02, not on exam day.
- **Not stated in the brief:** whether tasks about the factory count toward the five. The plan runs at least five lab tasks so the answer does not matter.
