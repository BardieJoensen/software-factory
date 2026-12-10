# Queue

Vertical slices, riskiest first. Each criterion names the check that proves it. `[xreview]` means the slice also gets a second, independent Opus review. "Live" means a real task on the developer's n8n and the real repository; it needs the developer at the gates.

Every live step adds its tasks to `docs/EVALUATION.md` the same day: issue, pull request, outcome, and each point where the developer had to step in. The report's evaluation is written from that file, so it has to exist from the first real task.

Cut line (D024): the working loop and its evidence come first. If S05 is not live by the evening of Mon 14 Dec, S09 is dropped; if S07 is not green by Wed 16 Dec, it is handed in as designed and tested but not live. S10 starts no later than Wed 16 Dec.

## Now
- [ ] S02 — basic A, refine: the developer writes a rough idea and gets back a specification in the fixed template, with at most three questions
  - the specification template and prompt v1 are files in `factory/prompts/`; tier 1 checks the workflow reads its prompt from them
  - tier 3: an owner comment on a `Ready for approval` issue sends it back through `Refining` with the comment in the model's input
  - `scripts/eval-prompt.sh` passes its criteria on at least 8 rough tasks on `gemma4:26b` and reports the result for `llama3.1:8b`
  - tier 3: when the model call fails, the issue is not stranded in `Refining`: the next run picks it up again or it ends in a state the developer sees
  - tier 3: the factory's own comment (marker `<!-- factory:refine -->`) never sends an issue back to `Refining`
  - tier 1: the model's node types are added to the lint's allowed list together with their rules
  - live: one real issue refined on the developer's n8n

## Next
- [ ] S03 — basic A, the rest of the loop: an approved task becomes `Building`, a pull request on `issue-N` becomes `Your QA`, a merge becomes `Done`
  - tier 3: `start-task` takes one `Approved` task and leaves a second one waiting while one is `Building`
  - tier 3: `track-prs` links a pull request to its issue by branch name and sets `Your QA`, then `Done` on merge or close
  - tier 3: with several `Approved` tasks, the oldest is taken first (the fake GitHub lists newest first, as GitHub does)
  - tier 3: an issue closed by the developer in any state (dropped from `Stuck`, for example) gets `Done`; a pull request closed without a merge also ends in `Done`
  - tier 1 runs the lab's own tests once `lab/` has a package
  - live: the first lab task goes through with the agent started by hand
- [ ] S04 — basic B, the runner: n8n hands over a task and gets back done, question or stuck without the developer [xreview]
  - tier 2: `POST /tasks` answers at once; the work happens on branch `issue-N`; the branch is pushed; `GET /results` returns the verdict
  - tier 2: a second task gets 409; a hanging agent is stopped at the limit and reported stuck; a non-owner task is refused
  - tier 2: when branch `issue-N` already exists (a retry from `Stuck`, a task sent back from `Your QA`), the runner continues on it instead of failing or starting over
  - tier 2: every run is stored with start, end, outcome, cost and turns from the first run on, so the evaluation covers every task and S08 only has to report
  - the real agent, run once by hand through the runner, returns a schema-valid verdict with cost and turns
- [ ] S05 — basic B, the loop closes: the factory opens the pull request, posts the agent's question, and starts again when the developer answers
  - tier 3: done → pull request and `Your QA`; question → comment and `Waiting for you`; owner answer → `Approved` and a new run that includes the answer; stuck → `Stuck`
  - tier 3: a task the developer sends back from `Your QA` (comment, then `Approved`) runs again with the developer's comments in the agent's input, on the same branch, and no second pull request is opened (the brief's extension "review comments back to the agent")
  - tier 1: `Approved` is set by a workflow only on the answered-question path
  - tier 1: the HTTP Request node is allowed only toward the runner, and the runner's shared secret comes from a credential, never from the JSON
  - live: two lab tasks go through with no hand-started agent
  - from here on the factory also builds the factory: at least two factory tasks are written as issues and built by it (candidates: the metrics table of S08, the ntfy push, a change to a workflow's JSON that the developer imports by hand after review)
- [ ] S06 — the runner checks the work itself: no change or failing tests means `Stuck`, and the pull request carries the real test result
  - tier 2: `no-change` and failing-tests fake agents are reported stuck although they say done
  - tier 2: `edit-tests` and a change under `.github/` are reported flagged; tier 3: the pull request gets the `Flagged` label and a warning
  - tier 3: the pull request body contains the test output the runner produced
- [ ] S07 — a safe agent: the agent runs in a container that reaches the model and nothing else, without a GitHub token [xreview]
  - a test inside the container: the model's host answers through the proxy, any other host does not
  - a test inside the container: no GitHub token in the environment or on disk, not root, only the task's checkout is mounted
  - tier 2 passes with the fake agent run through the same container path
  - live: one lab task goes through in the container
- [ ] S08 — metrics: the developer can see what the factory did, per task and in total
  - tier 2: each run records first-run success, questions, stuck, flags, duration, cost and turns
  - `factory-metrics` prints a table and writes the file the report uses; a unit test covers the totals
  - optional and small: a push through ntfy when a task reaches `Waiting for you` or `Stuck`
- [ ] S09 — AI review: each new pull request gets a review against the task's acceptance criteria as a comment
  - tier 3: a new pull request gets exactly one review comment, built from the issue's criteria and the diff
  - the review runs on a different model from the coding agent and never changes a label
  - live: reviews posted on at least two real pull requests
- [ ] S10 — hand-in: report, architecture diagram and a README an examiner can follow
  - the report covers every point in the brief and is at most 5 pages
  - `docs/EVALUATION.md` lists every task with its issue, pull request and outcome; at least five lab tasks are `Done`
  - a clean clone passes `scripts/gate.sh`
  - the report is in English, shows one real example of the AI step's output, and names the specification template and the prompt by file
  - the repository holds what the brief lists as deliverables where an examiner finds them from the README: workflows, runner, architecture diagram, template, prompt, the task list with links
  - a demo script for the oral exam, rehearsed once: issues staged in each state, one short task run live, and a fallback (the laptop model, a recorded run) when the server or the network is out of reach

## Later, only if everything above is done
- [ ] S11 — memory: finished tasks in Neo4j, used by the refine step, and a `search_past_tasks` MCP tool for the agent

## Tasks for the factory (issues, not slices)

The lab's rough ideas, in dependency order. Each is one issue written by the developer.

1. A healthy sample data set: a folder of files, a small SQLite database, a SQL dump and a list of file hashes
2. Scenario: the database dump is empty
3. Scenario: the database dump is cut off halfway
4. Scenario: the SQLite file is corrupt
5. Scenario: a folder is missing from the backup
6. Scenario: a file was changed after the hash list was written
7. Scenario: the dump is from an older version and a table is missing
8. Command line: list the scenarios and build one into a folder
9. For each scenario, a short file saying what is broken and what a drill should report
10. Overview report: all scenarios and their expected results

Task 1 runs in S03, tasks 2–3 in S05, one in S07, the rest as the factory allows. Small factory jobs (the ntfy push in S08, for example) may also go through the factory once S05 is done.

## Done
- [x] S01 — walking skeleton: an `Ideas` issue on a fake GitHub reaches `Ready for approval` through the real `refine` workflow in a disposable n8n, with a stub AI answer [xreview] — 2026-12-10, `2a344a8` + `0bccacb`, D014–D022, CI run 48540027579 green
  - `scripts/gate.sh` runs tiers 1–3 and exits 2 on a missing prerequisite → self-test case "Docker is missing"
  - `scripts/gate-selftest.sh` rejects every case in `scripts/gate_selftest.py` (unknown label, token, skipped state at tier 1 and tier 3, stranger's issue)
  - tier 3, `tests/loop/test_refine.py`: label history is `Refining` then `Ready for approval` with one comment; a stranger's issue, a closed issue, a pull request and an `Approved` issue are untouched
  - tier 2, `tests/runner/test_health.py`: the runner process answers `GET /health`
  - `scripts/labels.sh` run twice leaves the ten labels of `factory/labels.json` on GitHub (checked by hand with `gh label list`)
  - tier 1 runs from `scripts/hooks/pre-commit`; `.github/workflows/gate.yml` runs the gate and the self-test, and the run on `main` is green
