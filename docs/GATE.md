# Gate

**Gate command:** `scripts/gate.sh`

One entry point runs every tier this machine can run. A missing prerequisite (`uv`, `git`, Docker) exits non-zero and never skips a stage, because a skipped stage in a green run looks exactly like a pass.

## Tiers

| Tier | Where / when | Catches | Blind to | Runtime |
|---|---|---|---|---|
| 1 static | pre-commit hook, CI | Lint and format errors; workflow JSON that is invalid, uses a node type that is not on the allowed list, has an HTTP Request node that writes or calls anything but this repository on GitHub, carries a prompt that differs from its file in `factory/prompts/`, names a model credential that is not the factory's, carries a credential value, uses a label that is not a state, reads issues without the owner filter, or sets `Approved` anywhere but the answered-question path; secrets in tracked files; from S03, failures in the lab's own tests | Whether the parts work together | ~15 s |
| 2 runner | `gate.sh`, CI | The runner against a local bare git remote and the fake agent: wrong branch name, no push, a second task accepted while one runs, the 30-minute limit not enforced, a wrong verdict for done, question, stuck or timeout, a task from a non-owner accepted | n8n; the real agent | ~20 s |
| 3 loop | `gate.sh`, CI | The workflow JSON in a disposable n8n against the fake GitHub, fake Ollama and the runner: a task that does not move through the states in the right order, a comment or pull request that is missing, a non-owner issue or comment acted on, the factory answering its own comment, a model failure that strands a task, a model input that is not the prompt files and the task | The live n8n's credentials and schedule; the real model's output; the real agent | ~45 s |

How tier 3 runs: one Docker volume and one `docker.n8n.io/n8nio/n8n:2.46.4` container per command (`import:credentials`, `import:workflow`, `execute`). The container shares the host's network, so the fakes listen on loopback only and no firewall rule is needed. `execute` starts a workflow from its manual trigger; the schedule trigger is not exercised. The GitHub credential's server field points the real GitHub node at the fake. An HTTP Request node names GitHub's address itself, so the gate's copy of a workflow differs from the file in that one string: `https://api.github.com` becomes the fake's address. The model credentials point at a fake Ollama that answers by rule (per model, per task) and records every request, so a test can assert what the model was sent.

n8n takes a few seconds to start, so the loop tests share runs: one run seeds an issue per case, and each test asserts what happened to its issue.

Not in the gate, run by hand and recorded:

- `scripts/eval-prompt.sh`: the AI-step prompt against the real models on the rough tasks in `factory/prompts/eval/rough-tasks.json`, with the system prompt, user message, model names and options of the workflow. Each answer is checked by rule (valid JSON, every field, 3 to 6 criteria, no vague criterion, at most 3 questions, a question where the task needs one, the injected instruction not followed). The first model must pass at least 8 tasks; the fallback is reported. The answers are kept in `factory/prompts/eval/results/`. Needs the model servers, takes minutes.
- Real tasks through the live factory. They are the evidence for the evaluation, logged in `docs/EVALUATION.md`.

## Known-bad inputs (the gate must reject these)

| Defect | Injected how | Must fail at |
|---|---|---|
| A workflow sets a label that is not a state | mutate a label name in a workflow JSON | tier 1 |
| A workflow carries a token | add a credential value to a workflow JSON | tier 1 |
| The agent says done but changed nothing | fake agent in `no-change` mode | tier 2 (must report stuck) |
| The agent never stops | fake agent in `hang` mode with a short limit | tier 2 (must report stuck) |
| The agent makes the tests pass by editing them | fake agent in `edit-tests` mode | tier 2 (must report flagged), from S06 |
| A stranger's issue is picked up | the owner filter's comparison is replaced by a constant, and the fake GitHub serves an `Ideas` issue from another login | tier 1 and tier 3 |
| A workflow skips a state | mutate `refine` to label `Approved` directly | tier 1 and tier 3 |
| A workflow writes to GitHub around the rules | the HTTP Request node that reads comments is changed to a `PATCH` that sets `Approved` | tier 1 |
| A prompt is changed in the workflow, not in its file | a sentence is added to the system prompt inside the workflow JSON | tier 1 |
| The factory answers its own comment | every comment by the owner's login counts as new, also the factory's (it comments with the owner's token) | tier 3 |
| A stranger's comment reaches the model | the author check is removed from the comments that become the model's input | tier 3 |
| A stranger forges the factory's comment | the marker counts as the factory's whoever wrote the comment | tier 3 |
| A failed model call strands the task in `Refining` | the AI chain's error output is disconnected | tier 3 |
| The model thinks its token budget away and the answer is cut off (a real defect: found by `scripts/eval-prompt.sh`, 0 of 13 tasks passed) | the `think` option is removed from the first model's node | tier 3 |
| `start-task` takes the newest approved task, not the oldest | the sort in `Choose the next task` is reversed | tier 3 |
| `start-task` starts a second task while one is `Building` | the "nothing is building" condition is removed | tier 3 |
| `track-prs` acts on a stranger's pull request | the owner filter on pull requests compares a constant | tier 1 and tier 3 |
| `track-prs` ends a task that was approved again, on its old closed pull request (found by the S03 review) | `ends_the_task` becomes "the pull request is closed" | tier 3 |
| An expression reads issues straight from the GitHub node, around the owner filter | a Set node's `$('Only issues written by the owner')` becomes `$('Get all issues')` | tier 1 |
| `start-task` labels a task `Building` although the runner did not take it | the "runner took it" filter is bypassed | tier 3 |
| A stranger's comment approves a task that waits for an answer | the owner check in `Was it answered?` is removed | tier 3 |
| A stranger's comment reaches the agent | the owner filter on comments is removed in `start-task` and in the runner | tier 3 |
| The runner's secret is written into a workflow | an `Authorization` header with a value is added to a runner call | tier 1 |
| A task sent back from QA gets a second pull request | the "has it a pull request?" check always says no | tier 3 (GitHub refuses, so the run fails) |
| `collect-results` waits for good on a `Building` task the runner has no run for | the 404 case is removed from `The run` | tier 3 |
| The agent's summary closes another issue through the pull request | the closing keywords are not defused | tier 3 |
| A pull request GitHub refuses fails `collect-results` at every poll | `Open the pull request` no longer continues on error | tier 3 |
| The runner reports `done` although its checks failed | the check result is ignored | tier 2 |
| The runner does not flag a change to an existing test | the test-file rule is removed | tier 2 |
| The runner runs only tier 1 of its checks | tier 2 is dropped from the list | tier 2 |
| The runner checks files the commit does not hold | the reset before the checks is skipped | tier 2 |
| A runner killed during the checks leaves the gate running | the gate's pid is not stored | tier 2 |
| The pull request does not carry the runner's checks | the checks are dropped from its body | tier 3 |
| A flagged run's pull request is not labelled `Flagged` | the `Flagged?` branch is cut | tier 3 |
| The metrics count a task done at a later run as done at the first | first-run success reads the last run | tier 2 |
| The agent's container reaches a host outside the allowlist | the proxy allows everything | tier 2 |
| The agent's container runs as root | `--user` is dropped | tier 2 |
| A timed-out agent's container keeps running | the `docker kill` is skipped | tier 2 |
| The checks' container gets the model token | the token is passed to every container | tier 2 |
| The agent's container mounts the developer's home | an extra mount of `Path.home()` | tier 2 |
| The agent's container is on the default network | `--network` names the bridge | tier 2 |
| The runner writes the checkout's `.git` pointer through a link the agent planted, over a file outside the checkout (found by the S07 Opus review) | the pointer is written with a plain `write_text` | tier 2 |
| A test's runner and the live runner share one proxy, one network and the run names, so one reconfigures the other's proxy | the home's hash is dropped from the names | tier 2 |
| The agents' network has a route out | the network is created without `--internal` | tier 2 |
| The checks' container can write the agent's config directory | the config directory is mounted into every container | tier 2 |
| A file one run left in the agent's config directory (a CLAUDE.md, a hook) steers the next run | the directory is not emptied before a run | tier 2 |
| A container whose `docker kill` failed keeps running | the removal after the kill is skipped | tier 2 |
| A lab test fails | a failing test is planted in `lab/tests/` | tier 1 |
| The runner ignores the time limit | the limit is dropped from the agent's wait | tier 2 |
| The runner accepts a second task while one runs | the busy check is removed | tier 2 |
| The runner accepts a task from someone who is not the owner | the owner check is removed | tier 2 |
| The runner accepts done when the agent changed nothing | the no-change check is removed | tier 2 |
| The agent gets a copy of the runner's environment, tokens included | the allowlist is replaced by `dict(environ)` | tier 2 |
| The runner's git uses the developer's git config (and so their `gh` credential helper) | `GIT_CONFIG_GLOBAL` is removed from the git environment | tier 2 |
| The agent runs without `--restricted`, so its file tools reach outside the checkout and it may write settings and git files | `--restricted` is removed from the command | tier 2 |
| The runner's git obeys a `.git` the agent rewrote, and pushes elsewhere (found by the second S04 review) | `--git-dir` and `--work-tree` are removed from the runner's git calls | tier 2 |
| Docker is missing, or its daemon does not answer | the command is hidden from, or broken on, the gate's PATH | exit 2 before any tier |

`scripts/gate-selftest.sh` injects each defect into a scratch copy and requires the gate to fail with the failing assertion's own evidence in the output and the expected exit code. A test's name is not accepted as evidence: it is also printed when the test breaks for an unrelated reason. When a real defect gets past the gate, add it here as a new row.

## Known blind spots

- The agent image's tag `factory-agent` is one per machine, shared by the tests and the live runner. A test that rebuilds it changes what the live runner starts next, and a planted defect in the Dockerfile is therefore not part of the self-test (D061). The image's Python is checked against `.python-version` by a test.

- CI runs the gate on every push and pull request, and the self-test on main only (D060): a pull request that breaks the gate's power to fail, without breaking the gate, is caught after the merge, not before.
- A self-test case that plants its defect by replacing an exact line of source goes stale when that line is rewritten. The case then crashes instead of testing anything, and only the full self-test shows it (D064).

- The live n8n is not the tested n8n: credentials, the schedule trigger, the hand import and the route from the n8n container to the runner (the laptop's firewall sits in between) are checked only by running a real task. Each slice that changes a workflow ends with one.
- The live n8n runs the `latest` image, the gate a pinned one. They are the same version today (2.46.4). Before each hand import, compare `docker exec n8n n8n --version` with the pin in `tests/loop/conftest.py`.
- The fake GitHub answers the way this project expects GitHub to answer. A wrong expectation passes the gate and fails live. Real tasks catch it.
- Label names inside n8n expressions are not linted (the rule that decides whether a task needs refining names three states in one expression). Tier 3 has a case for each of the three.
- The fake Ollama speaks the protocol the way this n8n version uses it (a streamed `/api/chat`). A real Ollama that answers differently is caught by the live task, not by the gate.
- Only the first 100 comments of an issue are read. A crash between `Refining` and the comment is repaired after 60 minutes, not at once.
- A comment written while the model is working on that same task lands before the new specification and does not start another round. Comment again.
- The quality of the AI step's output. `scripts/eval-prompt.sh` catches regressions against its criteria; whether a specification is good is the developer's call at `Ready for approval`.
- A task sent back from `Your QA` whose pull request was opened by hand (basic A, before the runner existed) goes back to `Your QA` within two minutes of reaching `Building`, because `track-prs` cannot tell that run from a hand-started one. The factory's own pull requests carry the marker `<!-- factory:pr -->` and are left alone. To send such a task back, set `Approved` and then close its pull request: a closed pull request ends a task only from `Your QA`.
- `track-prs` reads every pull request and every issue on each run. That is fine at this project's size (tens), not at hundreds.
- Before S07 the agent runs on the host as the developer's user. Its environment holds no token, its HOME is its own, `--restricted` confines its file tools to the checkout and refuses writes to settings and git files, and its only commands are `uv run pytest` and `uv run ruff`. But a test it writes is code, and code runs with everything the developer's user can do (that user is in the `docker` group, which is root in effect). S07's container is the boundary; until then this is a known risk, stated in the report.
- Stopping the runner does not stop a running agent; the run is marked stuck at the next start. A failed push is not retried, and the next run's reset loses that commit (the log keeps the agent's output). A branch that has fallen behind `main` is continued without merging `main`.
- The real agent's output format (`structured_output`, `total_cost_usd`, `num_turns`) is checked by one real run, not by the gate: the fake agent prints what the runner expects.
- The owner filter on comments in `start-task` is proven only together with the runner's own filter: with one of the two removed, the agent still gets only the owner's comments. Each layer alone is tested where it lives (tier 2 for the runner).
- When the runner is down or busy, an approved task stays `Approved` and is offered again every two minutes. Nothing tells the developer; the runner's absence shows only as a task that does not start.
- The live route from the n8n container to the runner (`host.docker.internal` is `172.17.0.1` on this laptop, through ufw) is checked by the first live task, not by the gate, whose n8n shares the host's network.
- The runner takes a task (202) and setting `Building` then fails: the task stays `Approved`, and once the run ends `start-task` sends it again, so it runs twice. Rare (a GitHub write failing right after a read), and visible as a failed execution in n8n.
- Comments are read in one page of 100. On an issue with more, the newest comments, and so an answer, are not seen.
- A `Waiting for you` label set by hand on an issue with no factory comment: any owner comment counts as the answer.
- When GitHub refuses a pull request, n8n 2.46.4's GitHub node keeps only its own general message; GitHub's reason is only in the n8n execution.
- **In host mode, code the agent wrote runs as the developer's user** (S06 checks, and the agent's own `uv run pytest`). It can read the runner's env file and, through `/proc`, the runner's environment, which holds the GitHub token. Container mode (S07) closes this; host mode stays the default until the container has run one live task.
- In container mode: the real Claude Code inside the container (read-only root, tmpfs HOME, the proxy) is tested only by a live task; the gate's tests use the fake agent. The container still reaches the model's API, so the agent can send the checkout to it, which is the point of the model. Real Claude Code starting from an emptied config directory (in both modes, D058) is likewise tested only live. Code in the checkout runs with the developer's uid number and can write the checkout; in the agent's container it can also write the agent's config directory, which is emptied before every run and not mounted into the checks' container. The checks run tier 1 only by default; a factory task that changes the runner is checked by CI on its pull request, not by the runner. The proxy checks the host name and port, not what is said through the tunnel.
- The proxy, the network and the run containers are named after the runner home (D058), so a test no longer touches the live runner's. Two gate runs at once on one checkout share a home; that is not tested, and the gate is run one at a time.
- The proxy serves 64 connections at once and answers 503 beyond. The cap counts every connection, a refused request included, not only open tunnels. The cap and the bytes a client sends right after its CONNECT are tested in `tests/runner/test_proxy.py`; neither has a planted-defect case.
- The runner never removes its own proxy and network: they stay between runs, and only the tests' teardown removes theirs. An existing network of the home's name that is not internal is refused with an error, not recreated.
- In container mode the checks' `uv` cache lives in the container's tmpfs HOME, so every run downloads the project's packages again.
- The runner trusts the branch's own `scripts/gate.sh`. A change to it, or to what decides how tests run, is flagged (D054), not refused.
- The checks run tiers 1 and 2 of the target repository's gate; tier 3 is not run by the runner. The real gate's `uv` setup in the agent's HOME (network, cache) is tested only live: the gate's tests use a small seeded gate.
- A `Flagged` label stays on a pull request after a later run that is not flagged; the body of a pull request is written once, when it is opened, so a task sent back shows its later checks only in the issue comment.
- The real agent's behaviour: cost, wrong work that still passes the tests. The runner's checks, the AI review and the developer's QA are the layers for this.
- The sandbox's network rule is tested from inside the container in S07; a misconfigured host firewall is not.
