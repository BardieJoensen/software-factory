# Decisions

Append-only. `user` means the user decided. `auto` means the agent decided under the autonomy rules; review these when convenient. To overturn one, add a new entry that supersedes it.

## D001 — 2026-12-10 — The case is a broken-backup lab [user]
Chose the lab over the brief's chess game. It is the developer's own case, its tasks are small and testable with pytest and no Docker, and it does not depend on any other project. The restic scenario is dropped because it needs restic in the agent's environment. The chess ideas are kept as test inputs for the AI-step prompt.

## D002 — 2026-12-10 — Scope: advanced core plus metrics and AI review [user]
Basic A, basic B, the two required advanced parts (runner-side checks, sandboxed agent), then metrics and an AI review of each pull request. Neo4j memory and the MCP tool only if everything else is done. Chosen over "everything in the brief" because two other hand-ins share the deadline.

## D003 — 2026-12-10 — Public repository `BardieJoensen/software-factory` from the first commit [user]
Public from the start so the history is honest and readable by the examiners. The factory acts only on issues and comments written by the owner.

## D004 — 2026-12-10 — The agent builds; the developer runs the gates [user]
The developer imports every workflow into n8n by hand, sets `Approved` and does the QA on every task. Each slice ends with a short note on how to explain it at the exam.

## D005 — 2026-12-10 — Coding agent: Claude Code headless, Sonnet [auto]
`claude -p` with `--output-format json` and `--json-schema` so the run ends in a machine-readable verdict (`done`, `question` or `stuck`) instead of text the runner has to parse. Sonnet is the default model: enough for tasks of this size at a fraction of the cost of the larger models. The run's cost and turn count come from the same JSON and go into the metrics. Codex is not available to the developer any more. Revisit if the verdict proves unreliable on real tasks.

## D006 — 2026-12-10 — AI step on a local model [auto]
`gemma4:26b` on the home server through Ollama, at low temperature. It is free, private and already running, and using a different model from the coding agent gives the report a real cost and capability comparison. `llama3.1:8b` on the laptop is the fallback when the server is out of reach; the prompt is evaluated on both.

## D007 — 2026-12-10 — Runner: Python with Flask, one worker, SQLite [auto]
Flask because the developer knows it and can explain every line; FastAPI adds nothing here. One background worker thread enforces one task at a time; a second task gets HTTP 409. State in SQLite so a restart does not lose a running task's result. The runner commits and pushes; the agent only edits files.

## D008 — 2026-12-10 — `uv`, `ruff`, `pytest` [auto]
One `pyproject.toml` at the root, with the runner and the lab as packages. Same tools as the developer's Python course.

## D009 — 2026-12-10 — n8n with the GitHub node and schedule triggers [auto]
Labels as states, as in the brief. The GitHub node where it covers the call, the HTTP Request node where it does not. The image is pinned to 2.46.4 in the gate, the version the developer's live n8n runs.

## D010 — 2026-12-10 — The loop is tested in a disposable n8n against fakes [auto]
The gate starts a throwaway n8n container, imports the workflow JSON from the repository and runs it against a fake GitHub API, a fake Ollama and a fake agent. Chosen over testing on the live n8n because only the developer imports there (D004), and over testing against real GitHub because that needs tokens, is slow and is not repeatable. The GitHub credential's server field points the real GitHub node at the fake. Falls if S01 cannot make it work.

## D011 — 2026-12-10 — The agent gets its own config directory and token [auto]
The runner starts the agent with `CLAUDE_CONFIG_DIR` set to a directory of its own and a token from `claude setup-token`. Otherwise a headless run on the host loads the developer's personal instructions, hooks and MCP servers into the factory's agent. The same setup works unchanged inside the container.

## D012 — 2026-12-10 — Two fine-grained GitHub tokens [auto]
n8n's token: issues and pull requests on this repository. The runner's token: contents on this repository. Neither is the developer's own broad token, and the agent holds none.

## D013 — 2026-12-10 — Exam notes live outside the repository [auto]
The per-slice notes on how to explain each part are study material, kept in the developer's course folder. The repository holds the design and its reasons, not exam preparation.

## D014 — 2026-12-10 — `AGENTS.md` is tracked in this repository [auto]
The developer's machine-wide ignore file leaves agent instruction files out of repositories by default. Here the file is part of the factory: the coding agent works in a fresh checkout and reads its rules from it, so it is force-added, with `CLAUDE.md` as a symlink to it.

## D015 — 2026-12-10 — The gate's n8n shares the host network [auto]
The laptop's firewall (ufw, default deny on input) drops traffic from a Docker bridge network to the host, so a container could not reach a fake running on the laptop. The gate's n8n therefore runs with `--network host` and `host.docker.internal` mapped to loopback: the fakes listen on 127.0.0.1 only, nothing is published, and the gate needs no firewall change or sudo on any machine. It is safe because the gate only runs n8n's command-line commands, never the server. Chosen over running the fakes in containers, which would also have put the runner in a container.

## D016 — 2026-12-10 — Every workflow has a schedule trigger and a manual trigger [auto]
The schedule trigger is how the factory runs. The manual trigger is how `n8n execute` starts a workflow in the gate (it cannot start from a schedule trigger), and it lets the developer run one step on demand in a demo. The lint requires both.

## D017 — 2026-12-10 — Factory comments carry a hidden marker [auto]
n8n uses the developer's token, so the factory's comments have the developer's login. A comment written by the factory starts with an HTML comment such as `<!-- factory:refine -->`, so later workflows can tell the developer's own comments from the factory's. The marker is not a security boundary: only the owner's comments count in any case.

## D018 — 2026-12-10 — A state change replaces the issue's labels [auto]
The GitHub node's issue edit sends the whole label list, so setting a state sets exactly one label. An issue cannot be in two states, and labels that are not states do not survive a state change. Revisit if other labels on issues become useful.

## D019 — 2026-12-10 — The live n8n needs one firewall rule to reach the runner [auto]
Follows from D015's finding. For basic B the developer adds one ufw rule that lets n8n's Docker network reach the runner's port and nothing else. The runner then listens on that network's gateway address, not on all interfaces, and requires a shared secret. Chosen over putting the runner in a container, which would need the Docker socket to start the agent's container.

## D020 — 2026-12-10 — The lint works from a closed list of node types [auto]
Review of S01 showed that rules written for the GitHub node are bypassed by any other node that can make an HTTP call. The lint now fails on a node type that is not on its list, so adding a kind of node means deciding its rules in the same change. Secret detection covers key names in any spelling, header-style name and value pairs, and strings inside lists.

## D021 — 2026-12-10 — The gate self-test demands the assertion's evidence [auto]
Review of S01 showed that expecting a test's name let any failure of that test count as "defect rejected", including Docker being unavailable. Each case now names the text only the intended assertion prints, and the expected exit code.

## D022 — 2026-12-10 — Review findings from S01 that were not acted on [auto]
- The pre-commit hook checks the working tree, not the staged snapshot. Kept: the hook is an early warning on the developer's machine, and CI runs the full gate on what was actually committed.
- The owner check compares the login, not the numeric user id. Kept: a login is readable in the workflow and in a demo, and it only becomes unsafe if the owner renames the account and someone else takes the old name. Revisit if the account is ever renamed.
- The fake GitHub does not send pagination `Link` headers. Kept for now: it honours `per_page` and `page`, and no workflow handles more than a page of issues. Revisit if a list can exceed 100 items.

## D023 — 2026-12-10 — Push to `main` when the gate is green [user]
The developer gave standing permission to push this repository's `main` after a slice's gate is green. It covers `git push origin main` only: no force push, no other repository, and pull requests and issues are still the developer's or the factory's to open.

## D024 — 2026-12-10 — Check against the brief (version 2): five additions and a cut line [auto]
The plan was read against the brief line by line. Every required part of basic A, basic B and the first two parts of advanced was already in the queue. Added:
- a closed issue in any state becomes `Done` (the brief's "close it to drop it" from `Stuck`), S03;
- a retried or sent-back task continues on the existing branch with the developer's comments and without a second pull request, S04 and S05. This is the brief's extension "review comments back to the agent" and costs little once comments are part of the agent's input;
- the factory builds part of the factory once S05 is live (the brief recommends it), at least two tasks;
- run data is stored from the first automated run (S04), and `docs/EVALUATION.md` is kept from the first live task, because "quality of the evaluation" is graded and cannot be reconstructed afterwards;
- S10 gets a rehearsed demo script with a fallback, since the oral exam grades the demonstrated factory.
The report is written in English, the language of the brief and the course material.
Cut line with eight days left and two other hand-ins: the working loop and its evidence come before extensions. S09 is dropped first, then S07 is handed in as tested but not live.
Not followed, on purpose: the brief's tip to let the coding agent build workflows through an n8n MCP server. Workflows are tested in a disposable n8n instead (D010) and imported by hand, which the brief itself names as the quality check.
