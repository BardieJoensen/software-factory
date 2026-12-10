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
