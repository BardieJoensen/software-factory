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

## D025 — 2026-12-10 — The AI step is n8n's own chain node with a fallback model; the model fills fields and n8n writes the comment [auto]
The `refine` workflow uses the Basic LLM Chain node with two Ollama chat models: `gemma4:26b` on the server and `llama3.1:8b` on the laptop as the chain's fallback. The model answers with one JSON object; n8n renders it into the template. Rejected: an HTTP call to Ollama (less of n8n, and one more address to guard), and n8n's structured-output parser (it adds its own instructions to the prompt, so the prompt in the repository would not be the prompt the model gets). Rules that must hold (the marker line, at most three questions, the sections) are kept by n8n, not asked of the model.

## D026 — 2026-12-10 — Prompt files are the source; the workflow carries a generated copy [auto]
n8n cannot read a file from the repository. `factory/prompts/embed.py` writes the system prompt, the user message and the template into the workflow JSON, and the lint fails when the copy differs from the files. The same module renders them in Python, so the evaluation sends the text n8n sends and the tests know the exact comment n8n should post. From here on the workflow JSON is kept in the format `json.dumps(indent=2)` writes.

## D027 — 2026-12-10 — One read of the open issues; comments through a guarded HTTP Request node [auto]
n8n's GitHub node cannot list an issue's comments, so `refine` reads them with an HTTP Request node. The lint allows that node type only with method GET, only on this repository's address on `api.github.com`, and only with the factory's GitHub credential; every write still goes through the GitHub node. Because the HTTP Request node names GitHub's address itself, the gate replaces that one string in its copy of the workflow (see `docs/GATE.md`). The workflow reads all open issues once and filters by state in n8n, so one run has one path and each issue keeps its own data through it.

## D028 — 2026-12-10 — A failed AI step hands the task back with a failure comment [auto]
When both models fail, or the answer is not usable JSON with a description and acceptance criteria, the issue gets a comment marked `<!-- factory:refine-failed -->` and the label `Ready for approval`. The developer's next comment starts a new try with everything said so far. Rejected: back to `Ideas` for an automatic retry, which loops every two minutes while a model is down and shows the developer nothing. The comment never carries the error text, because it can name the model server's private address and the issue is public. A task left in `Refining` by a crash is taken again after 60 minutes; the workflow's own time limit is 50.

## D029 — 2026-12-10 — A factory comment is the marker and the owner's login together [auto]
The factory comments with the owner's token, so its comments are "written by the owner". They are told apart by the marker, and the marker counts only on a comment by the owner's login, so a stranger cannot forge a specification or hide the owner's comment behind one. Extends D017.

## D030 — 2026-12-10 — S02 was not built test-first; planted defects stand in [auto]
The workflow was built in a trial run against the fakes before its tests were written, so the tests were never seen failing on missing behaviour. Instead the self-test got five new defects (own comment restarts refining, a stranger's comment reaches the model, a failed model call strands the task, a prompt edited in the workflow, an HTTP Request node that writes), and each is rejected with the intended assertion's text. The loop tests share three n8n runs to keep the tier at about 45 seconds.

## D031 — 2026-12-10 — The prompt is measured on 13 rough tasks with rules a program can check [auto]
`scripts/eval-prompt.sh` sends the ten lab ideas, a vague task, a task with an injected instruction and a second round with a developer comment to the real models. It checks structure, 3 to 6 criteria, no vague criterion, at most 3 questions, a question where one is needed, and that the injected instruction is not followed. Whether a specification is good stays the developer's judgement; the answers are kept in `factory/prompts/eval/results/` to read. The server's address comes from `OLLAMA_SERVER_URL` and is never written to a file.

## D032 — 2026-12-10 — Both models answer without thinking first [auto]
The first run of `scripts/eval-prompt.sh` on `gemma4:26b` passed 0 of 13 tasks: the model thinks before it answers, the thinking counted against the 1500-token limit, and the JSON came back cut off or empty after about 70 seconds. With `think` off the same task took 30 seconds and ended normally. Both model nodes now set `think: false`, the loop test asserts that the request carries it, the self-test removes it as a known-bad input, and the evaluation reports an answer that hits the token limit as a broken rule. The gate could not have found this: its model is a fake. Rejected: a larger token limit with thinking on, which doubles the time per task for a rewriting job.

## D033 — 2026-12-10 — First evaluation of `refine-v1`: `gemma4:26b` stays the first model [auto]
With thinking off, `gemma4:26b` passed 10 of 13 rough tasks at about 22 seconds each, and `llama3.1:8b` passed 11 of 13 at about 9 seconds. The rules a program can check do not separate them; reading the answers does. On the command-line task gemma named the error case and the missing target folder, while llama dropped the scenario name from the build command. So gemma stays first and llama stays the fallback that keeps a demo alive. Neither followed the injected instruction. Known weaknesses, left for a prompt v2: gemma writes "correctly" into a criterion in 2 of 13 answers, and the second-round task fails on both models because its previous version has two criteria and the prompt says to keep what the developer did not ask to change, which is a flaw in the task set as much as in the models.

## D034 — 2026-12-10 — Review of S02: what was fixed and what was not [auto]
Fixed: the HTTP Request node is held to a closed list of settings (no proxy, header or body, no `..` in the address); the lint compares the chain's whole message list and prompt source with the files, not only the first message; a disabled node and a filter that passes items on when it fails are rejected; n8n and `embed.py` now render an answer with wrong types the same way, and blank acceptance criteria no longer count; a comment or issue without a user no longer stops the run; the self-test plants a forged marker.
Not acted on:
- A stranger's comment moves `updated_at` and so delays the hourly retake of a task left in `Refining`. Kept: the retake is a repair for a crash, the developer can set `Ideas` by hand, and a clock built from comment times would add a second read for a rare case.
- A comment the developer writes while the model is working on that task lands before the new specification and is not picked up, and a label set by hand in that window is replaced. Kept and listed as a blind spot: the window is the model's run time, and commenting again starts a new round.
- The fallback model has a 4096-token context and no call has its own time limit. Kept: the laptop has 6 GB of GPU memory, the prompt is about 700 tokens, and the workflow's 50-minute limit ends a hung call.

## D035 — 2026-12-15 — `start-task`: one task at a time, the oldest first, chosen in a Set node [auto]
The factory is busy while any of the owner's open issues is `Building`; `Waiting for you` and `Stuck` do not block, because no agent is running for them. The oldest task is the lowest issue number. One Set node, run once per execution, collects the numbers in `Building` and in `Approved` from all of the owner's issues, and a filter lets the run go on only when nothing is building and something is approved. Chosen over a Code node, which the closed node list (D020) would have to admit with rules of its own. In S03 the workflow only sets the label; the developer starts the agent by hand (basic A). S05 adds the call to the runner.

## D036 — 2026-12-15 — `track-prs`: the branch names the issue, and the factory's own pull requests are left to the factory [auto]
A pull request belongs to issue N when its branch is exactly `issue-N`; only the newest pull request of a branch counts, so an old closed one cannot end a task that has a new one. A merged or closed pull request makes its open issue `Done` and closes it; an issue the developer closed in any state gets `Done` (the brief's "close it to drop it"). An open pull request moves its issue to `Your QA` only from `Building`, and only when it was opened by hand (basic A). A pull request the factory opens (S05) starts with `<!-- factory:pr -->` and is moved by the workflow that opens it, so a task sent back from QA can build again on the same pull request without `track-prs` moving it to `Your QA` mid-run. The issues and pull requests are each read once per run and joined in a Set node, which avoids a read per pull request and a failed run on a branch that names a missing issue.

## D037 — 2026-12-15 — The gate runs the lab's tests once the lab has Python code [auto]
Tier 1 runs `uv run pytest lab` when git lists any Python file under `lab/`, and says so when there is none. It is not a skipped tier: an empty lab has no tests to run. Once code exists, a lab with no tests fails the gate (pytest exit 5), on purpose.

## D038 — 2026-12-15 — n8n 2.46.4's GitHub node can open a pull request [auto]
Its `pullRequest` resource has `create`, `get`, `update` and more, so S05 opens pull requests with the GitHub node and its credential. The HTTP Request node stays read-only (D027).

## D039 — 2026-12-15 — The cut line is applied: S09 is dropped [auto]
D024 set the rule: if S05 is not live by the evening of Mon 14 Dec, the AI review (S09) is dropped. On Tue 15 Dec S02 was built but not yet live and S03–S05 were not started, so S09 is out. S07 is next in line under the same rule (green by Wed 16 Dec, or handed in as tested but not live).

## D040 — 2026-12-15 — The runner's API: one task in, the latest run per issue out [auto]
`POST /tasks` takes `issue`, `title`, `author`, `spec` and the comments, and answers 202 at once (400 bad input, 401 no secret, 403 not the owner, 409 busy). `GET /results/<issue>` gives the latest run of an issue and `GET /results` the last 100. n8n will poll `GET /results/<issue>` for each issue labelled `Building` and act only on a finished run, so the label itself is the acknowledgement and no extra endpoint is needed. Every route but `/health` needs `Authorization: Bearer <RUNNER_SECRET>`, compared in constant time.

## D041 — 2026-12-15 — The runner commits and pushes after every verdict, on the branch it continues [auto]
The runner keeps its own clone in `RUNNER_HOME/work`. A run starts from `origin/issue-N` when that branch exists, else from `origin/main`. Whatever the agent left is committed as "software-factory runner" and pushed for every verdict, so work done before a question is there when the answer comes. `done` with no commit beyond `main` becomes `stuck` ("changed nothing"), which is the first of the runner's own checks (S06 adds the rest).

## D042 — 2026-12-15 — Children of the runner get an allowlisted environment, and git ignores the developer's config [auto]
The agent and git inherit only `PATH, HOME, LANG, LC_ALL, TERM, TMPDIR`; the agent also gets its own `CLAUDE_CONFIG_DIR` and `CLAUDE_CODE_OAUTH_TOKEN` (D011), git gets the runner's GitHub token through an inline credential helper and only for fetch and push. Git also runs with `GIT_CONFIG_GLOBAL=/dev/null`: the developer's `~/.gitconfig` has a `gh auth git-credential` helper for github.com, so without this the runner's git could push with the developer's own broad token. Found by the parent when reading the builder's code, now a tier 2 test and a self-test case. Hooks are off in the runner's git, because the agent could write one into the clone.

## D043 — 2026-12-15 — The agent's prompt is a versioned file, and the verdict a JSON schema [auto]
`factory/prompts/agent-task-v1.md` has the course's four parts (task, context, constraints, done) plus how to end: `done` with a summary, `question` with one specific question instead of a guess, or `stuck` with a reason. The prompt goes in on stdin (a variadic flag would swallow a positional prompt, and stdin keeps it out of `ps`). The verdict schema is `factory/runner/verdict.schema.json`, passed with `--json-schema`; `read_result` in `factory/runner/agent.py` is the only code that knows Claude Code's output shape, and anything it cannot use becomes `stuck` with the reason.

## D044 — 2026-12-15 — The runner's settings live in a private env file [auto]
`scripts/runner.sh` reads `~/.config/software-factory/runner.env` (or `RUNNER_ENV_FILE`) and refuses it when group or others have any permission. It holds `FACTORY_OWNER`, `RUNNER_SECRET`, `RUNNER_REMOTE`, `RUNNER_GITHUB_TOKEN` and `CLAUDE_CODE_OAUTH_TOKEN`. Run data, the clone, the agent's config directory and the logs live in `~/.local/share/software-factory/runner`, outside the repository, so the agent's checkout is not nested in the developer's.

## D045 — 2026-12-15 — S03 and S04 were built in parallel [auto]
S04 was built by a delegated builder in its own worktree from a written contract while the parent built S03, to win a day before the hand-in. The two met in `scripts/gate_selftest.py` only, merged by hand. The parent read the runner's code before accepting it, which found D042.

## D046 — 2026-12-15 — Review of S03: what was fixed and what was not [auto]
Fixed: a pull request closed without a merge ended its task from any state, so a task the developer approved again after closing its pull request was set `Done` mid-build; now a close ends a task only from `Your QA`, a merge always does, and an open pull request moves only a `Building` task. The lint now rejects an expression that takes issues or pull requests straight from the GitHub node by name, around the owner filter. Tests added: a stranger's `Building` issue does not block `start-task`; a hand-opened pull request on a task that is not `Building`; the factory's merged pull request; a closed issue with no state label.
Not acted on:
- A closed issue of the owner's with any label gets `Done`, replacing labels such as `bug` (D018). Kept: every issue in this repository is a factory task.
- `start-task` and `track-prs` are separate executions that can overlap. Kept: their writes touch different states, and a task is taken only after a read that shows nothing `Building`.

## D047 — 2026-12-15 — First review of S04: the run never stays `running` [auto]
Fixed, each with a test: a git command has a time limit (120 s, and a transfer slower than 1 kB/s for a minute is given up), runs in its own process group and is killed with it, so a stalled fetch or push cannot keep the factory busy until a restart; recording a run's end is tried twice, and a run whose thread cannot start is marked stuck; whatever the agent leaves running in its process group is killed when it ends, and the agent's stdin and output replace characters they cannot encode; an issue number beyond SQLite's integer is a 400 (or a 404 on `GET /results/<issue>`), not a 500; a git error is masked for the token before it is cut, and names the git command after any `-c` pairs; the credential helper is tested with `git credential fill`.
For S05, from the same review: `GET /results/<issue>` gives the latest run, so n8n sets `Building` only after the runner answered 202. Then a poll can never read the previous run of a task as the current one.

## D048 — 2026-12-15 — Second (Opus) review of S04: the agent is held to its checkout [auto]
Verdict: accept with fixes. Fixed, each with a test and, where it guards a boundary, a self-test case:
- The agent could rewrite the clone's `.git/config` (a `pushurl`, an `fsmonitor` command) and the runner's git obeyed it. The git directory now lives outside the checkout (`RUNNER_HOME/git`) and is named on every git call with `--git-dir` and `--work-tree`; `core.fsmonitor` is off; the `.git` pointer in the checkout is rewritten before each run.
- `Read`, `Edit` and `Write` were allowed on every path. The agent now runs with `--restricted` (file tools confined to the checkout, settings files in the clone ignored, writes to settings and git files refused without a person) and `--tools` naming the six tools it has; its HOME is `RUNNER_HOME/agent-home`, not the developer's.
- A runner that was stopped left the real agent running without a limit (it is in its own session). The agent's pid is stored with the run, and a restarted runner kills that process group, but only after `/proc/<pid>/environ` shows our `CLAUDE_CONFIG_DIR`, so a reused pid is never a stranger's process.
- The no-secrets test now requires the agent's environment to be a subset of the allowlist, not only free of four names. The runner masks its secret and both tokens in the agent's summary, question and reason, which S05 posts on a public issue.
- Prompt v2 (`factory/prompts/agent-task-v2.md`): names the verdict's JSON fields, puts the specification and the comments between markers, and says that the branch may hold earlier work and that a comment may answer the agent's question or ask for changes.
- `done` on a continued branch with no new commit in this run is `stuck` (the branch was ahead of `main` from the earlier run).
- The fake agent reads its parent's pid before it starts work, so it cannot outlive a runner that dies early (two had been left running by a self-test run and were stopped).
Duplicate of D047: git had no time limit.
Not verified without a real run: that `Bash(uv run pytest:*)` is parsed as meant inside a comma list, and whether Claude Code puts its Bash commands in their own process group (which would escape the group kill). The real run in S04's last criterion checks the first; the second is listed as a blind spot.

## D049 — 2026-12-15 — The runner listens where `host.docker.internal` points [auto]
In the live n8n container `host.docker.internal` is mapped to `host-gateway`, which on this laptop is `172.17.0.1` (the default Docker bridge's address on the host), not the gateway of n8n's own network (`172.19.0.1`). The laptop's Ollama already answers n8n there. So the runner listens on `172.17.0.1:8377` (`RUNNER_HOST`), and one ufw rule lets n8n's network (`172.19.0.0/16`) reach that address and port. Refines D019, which assumed the gateway of n8n's network. The workflows name `http://host.docker.internal:8377`; the gate's copy names the test runner's port instead, the same way it swaps GitHub's address.

## D050 — 2026-12-15 — S05: `Building` means the runner has the run; `collect-results` reports [auto]
`start-task` sends the task (the newest specification the factory wrote, else the issue's text; and the owner's comments since that specification, which include the agent's earlier question and the developer's answer or review notes) and sets `Building` only after the runner answered 202. A runner that is down or busy leaves the task `Approved` for the next poll, and `GET /results/<issue>` can never return an older run as the current one (D047). `collect-results` asks the runner about the one task that is `Building` and acts on a finished run: `done` opens a pull request with the GitHub node (only when the branch has no open one: a task sent back keeps its pull request) and sets `Your QA`; `question` quotes the question in a comment and sets `Waiting for you`; `stuck` gives the reason and sets `Stuck`. A second branch sets `Approved` on a `Waiting for you` task when the owner wrote a comment after the factory's last one; this is the only `Approved` a workflow sets, and the lint allows it on that node only. The HTTP Request node may now also call the runner, held to POST `/tasks` and GET `/results/` with the runner's header credential; the secret lives in that credential.

## D051 — 2026-12-15 — The loop tier runs the real runner [auto]
Tier 3 starts the real runner with the fake agent and a local bare repository, on a port the gate's copy of the workflows names. One test module tells the whole story (done, question and answer, stuck, sent back from QA, runner down) through the real workflows, so the contract between n8n and the runner is tested, not assumed. The fake agent takes its mode from the last mode line it is given, so the developer's comment in a test can change what the next run does. The story adds about 70 seconds to tier 3.

## D052 — 2026-12-15 — Review of S05: no task may stay `Building` for good [auto]
The review (Sonnet, fresh context) found no security defect, and three ways a task could stay `Building` for ever, which with one task at a time stops the whole factory. Fixed: when the runner answers 404 for a `Building` task (set by hand, or the runner's database was reset), `collect-results` makes it `Stuck` with that reason; when GitHub refuses the pull request (a token without the permission, no commits, one already open), the node continues on error and the task becomes `Stuck` with a comment that names the branch, instead of the workflow failing at every poll. n8n 2.46.4's GitHub node keeps only its own general message on a failure, so the comment points to the n8n execution for GitHub's. The label is now set before the comment, so a failed write cannot post the same comment at every poll. The agent's summary in the pull request has its closing keywords defused with a zero-width space, so a summary saying "fixes #7" cannot close issue 7 on merge. Tests for each, and four planted defects. Not fixed, written as blind spots in `docs/GATE.md`: the runner takes a task and the `Building` label then fails (the task stays `Approved` and runs a second time after the first ends); a task with more than 100 comments (no paging); a `Waiting for you` set by hand with no factory comment, where any older owner comment counts as the answer. Rejected: linting the `jsonBody` of the POST to the runner; the runner is the only place it can go, and the runner filters what it reads.

## D053 — 2026-12-15 — S06: the runner runs the repository's own gate, after the push [auto]
After the agent says `done`, the runner runs `scripts/gate.sh 1` and `2` of the clone (tier 3 needs Docker), each with its own time limit (`RUNNER_CHECK_LIMIT`, 900 s), in its own process group, with the agent's environment minus the model token. Failing checks turn `done` into `stuck`; the output, masked, goes into the run (the last 4000 characters) and into the pull request. The checks run after the commit and the push, so nothing they write can reach the branch, and a run whose checks fail still leaves its work on the branch. Built in a worktree by a builder from a written contract (4c1951d), merged in 6c1e2c1.

## D054 — 2026-12-15 — The runner flags, it does not refuse [auto]
The runner runs the branch's own gate, so an agent could rewrite it to pass. Refusing such a change would also refuse a factory task that improves the gate (the factory builds itself too), so the run is flagged and the developer decides in QA: changes to an existing test, to `.github/`, to `scripts/`, and to any file that decides how the tests run or what they install (`conftest.py`, `pyproject.toml`, `uv.lock`, `pytest.ini`, `tox.ini`, `setup.cfg`, `ruff.toml`, `sitecustomize.py`), new or not, at any depth. A flag never changes the verdict. `collect-results` puts `Flagged` on the pull request and the flags in its body.

## D055 — 2026-12-15 — Review of S06: the checks see only the commit, and a restart stops them [auto]
The review (Sonnet, fresh context) found no way around the checks' exit codes, and these gaps, all fixed: the checks ran on the clone as the agent left it, so an ignored file (a `conftest.py` hidden by `.gitignore`, or a changed `.venv`) could decide the result, and a changed `.git` pointer could make the gate skip the lab's tests; the clone is now reset to exactly the commit, ignored files and `.venv` included, before the checks. The gate's process was not recorded, so a runner killed during the checks left the gate running; its pid is now stored like the agent's and the next start stops it. A new `conftest.py` and test configuration at any depth are flagged. The log is read back from its last 64 KB only. The flags are masked like the agent's words. Tests for each, and planted defects for tier 2 being skipped, the reset being skipped, and the pid not being recorded. Not fixed, and the reason S07 matters: the checks, like the `uv run pytest` the agent may run itself, execute code the agent wrote as the developer's own user. That code can read whatever the developer can, including the runner's env file and, through `/proc`, the runner's environment with the GitHub token. Only a separate user or a container (S07) closes this.

## D056 — 2026-12-15 — S08: metrics from the runner's own record, no new storage [auto]
Everything the report needs per task is already in the runner's SQLite record of each run: status, start and end, cost and turns from the agent's JSON, the checks and the flags. `factory/runner/metrics.py` groups the runs by issue and sums them; `scripts/factory-metrics.sh` prints the table and, with `--out`, writes `docs/METRICS.md` for the report. A task is an issue, and its runs are every start of the agent for it, so first-run success means done with no question, send-back or retry. Rejected: a metrics table of its own, or Grafana; the runner's record is the single source, and the numbers are few. The ntfy push is not built: optional in the plan, and the developer watches GitHub during the live run anyway.

## D057 — 2026-12-15 — S07: the agent and its checks in a container with one way out [auto]
With `RUNNER_AGENT_MODE=container` the runner starts the agent, and the checks that run the agent's code, in the `factory-agent` image (`factory/agent-image/Dockerfile`: Python, uv, git, Claude Code 2.1.347 from Anthropic's installer). The container runs as the developer's uid (so the checkout keeps its owner) but not root, with all capabilities dropped, no new privileges, a read-only root, tmpfs `/tmp` and HOME, and pids and memory limits. It mounts only the checkout, its git directory (read-only, for the gate's `git ls-files`) and the agent's own config directory. It sits on an `--internal` Docker network whose only way out is `factory/runner/proxy.py`, a CONNECT proxy of about a hundred lines, standard library only, that tunnels to `api.anthropic.com`, `pypi.org` and `files.pythonhosted.org` and refuses everything else. The model token is passed by name to the agent's container only. Containers carry a name and a label; a time limit kills them with `docker kill`, and the next start removes any left by a dead runner. Decisions the builder made: the checks run tier 1 only in container mode (`RUNNER_CHECK_TIERS`), because the real gate's tier 2 needs Docker, which the container must not have; the tests' servers run in containers on the bridge, because the host's firewall drops traffic from containers to the host; the image and the proxy are rebuilt when their files change. The default stays `host` until one live task has gone through the container. Built in a worktree by a builder from a written contract (7c1fb68), merged in dcfc140; tier 2 now needs Docker and takes about 65 s.

## D058 — 2026-12-15 — S07 review (Opus): one blocker and five more problems fixed [auto]
An independent Opus review of S07 (7c1fb68) found one blocker and five more problems. All are fixed in 0ab4ee9, 12ab660 and 7306bc2, built in a worktree from a written contract, checked, and merged as a fast-forward. (1) Blocker: the runner rewrote the checkout's `.git` pointer with `write_text`, which follows a symlink, so the agent could plant `.git` pointing at `~/.config/software-factory/runner.env` and the runner would overwrite that file on its next run; a named pipe at `.git` would hang the runner. `Repo.point_to_git_dir` now removes whatever is there without opening it and creates the file with `O_EXCL|O_NOFOLLOW`. (2) One global proxy, network and set of run names served every runner home, so the tests reconfigured the live proxy's allowlist. The names now carry a hash of the home, the network and the proxy are checked before every run, and the tests remove their own at teardown. (3) The network's `--internal` flag was never checked, and the host's gateway address answered on it. The network is now created `--internal` with `gateway_mode_ipv4=isolated` (no gateway address). An existing network that is not internal is refused with an error, not recreated: removing a network someone made by hand is not the runner's call. (4) The agent's config directory persisted between runs and was mounted into the checks' container too, so a hook or a CLAUDE.md written by the agent's code would steer later runs. It is now mounted for the agent only and emptied before every agent run, in both modes. (5) A failed `docker kill` raised and left the container running; the container is now removed in a `finally`, and the process group is always stopped. (6) `RUNNER_CHECK_TIERS` had to be set by hand in container mode and accepted `2` alone. It now defaults to `1` in container mode and `1,2` in host mode, and must include tier 1. Smaller fixes: a probe test searches every mount for the tokens; `RUNNER_AGENT_MOUNTS` takes only existing regular files outside `/run`, `/proc`, `/sys` and `/dev`; the docker client gets five variables, not the runner's environment; the proxy serves 64 connections at once, reads unbuffered (the bytes after a CONNECT were lost) and keeps a quiet tunnel open for 900 s; the base image is pinned by digest, and the Dockerfile says what Anthropic's installer verifies (a checksum from the same server, no signature). The blueprint's `factory/sandbox/` is `factory/agent-image/` plus `factory/runner/container.py` and `proxy.py` in the code; the blueprint now says so. The self-test has six new planted defects. Host mode stays the default until one live task has gone through the container.
