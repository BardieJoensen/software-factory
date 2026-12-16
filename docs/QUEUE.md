# Queue

Vertical slices, riskiest first. Each criterion names the check that proves it. `[xreview]` means the slice also gets a second, independent Opus review. "Live" means a real task on the developer's n8n and the real repository; it needs the developer at the gates.

Every live step adds its tasks to `docs/EVALUATION.md` the same day: issue, pull request, outcome, and each point where the developer had to step in. The report's evaluation is written from that file, so it has to exist from the first real task.

Cut line (D024): the working loop and its evidence come first. If S05 is not live by the evening of Mon 14 Dec, S09 is dropped; if S07 is not green by Wed 16 Dec, it is handed in as designed and tested but not live. S10 starts no later than Wed 16 Dec.

## Now
Live since 2026-12-16: six tasks went from an issue to a merged pull request through the factory, the last in container mode (`docs/EVALUATION.md`, `docs/METRICS.md`, D060–D062). S02 to S08 are built, reviewed and run live; S10, the hand-in, is what remains.

- [x] S02 — basic A, refine: the developer writes a rough idea and gets back a specification in the fixed template, with at most three questions
  - the specification template and prompt v1 are files in `factory/prompts/`; the workflow carries a generated copy → tier 1 `test_lint_rejects_a_prompt_that_is_not_the_file`, tier 3 `test_the_model_gets_the_prompt_files_and_the_rough_task` and `test_the_comment_is_the_models_answer_in_the_template`
  - an owner comment on a `Ready for approval` issue sends it back through `Refining` with the comment and the previous version in the model's input → tier 3 `test_an_owner_comment_sends_the_task_back_through_refining`
  - at most three questions reach the developer, whatever the model answers → tier 3 `test_at_most_three_questions_reach_the_developer`
  - `scripts/eval-prompt.sh` passes its rules on at least 8 of the 13 rough tasks on `gemma4:26b` and reports the result for `llama3.1:8b`; the answers are in `factory/prompts/eval/results/` (2026-12-10: 10 of 13 and 11 of 13, D033)
  - when the model fails or its answer cannot be used, the issue ends in `Ready for approval` with a failure comment, and the fallback model is tried first → tier 3 `test_a_failed_model_call_ends_in_a_state_the_developer_sees`, `test_the_fallback_model_answers_when_the_first_fails`; a task left in `Refining` is taken again after an hour → `test_a_task_left_in_refining_is_picked_up_again`
  - the factory's own comments never send an issue back to `Refining`, and neither does a stranger's comment or a forged marker → tier 3 `test_the_factorys_own_comment_never_sends_a_task_back`, `test_a_strangers_comment_never_sends_a_task_back`, `test_a_stranger_cannot_forge_the_factorys_comment`, `test_a_second_run_changes_nothing`
  - the new node types are on the lint's allowed list with their rules → tier 1 `test_lint_rejects_a_write_through_an_http_request`, `..._an_http_request_to_another_address`, `..._a_model_with_an_unknown_credential`, `..._a_chain_without_a_prompt_file`
  - the self-test rejects the seven new defects in `docs/GATE.md`
  - live: one real issue refined on the developer's n8n

## Next
- [x] S03 — basic A, the rest of the loop: an approved task becomes `Building`, a pull request on `issue-N` becomes `Your QA`, a merge becomes `Done` — built and reviewed 2026-12-15 (`72780fb`, review fixes in the next commit), live step open (D035–D038, D046)
  - `start-task` takes one `Approved` task and leaves the others waiting while one is `Building` → tier 3 `test_the_oldest_approved_task_becomes_building`, `test_only_one_task_is_started`, `test_a_task_waits_while_another_is_building`, `test_a_strangers_task_is_never_started`
  - with several `Approved` tasks, the oldest (lowest number) is taken first, although the fake GitHub lists newest first as GitHub does → tier 3 `test_the_oldest_approved_task_becomes_building`; self-test "start-task takes the newest approved task"
  - `track-prs` links a pull request to its issue by branch name (`issue-N` exactly, the newest pull request per branch) and sets `Your QA` (only from `Building`); a merge sets `Done` and closes the issue, and so does a close without a merge from `Your QA` → tier 3 `test_a_pull_request_moves_a_building_task_to_your_qa`, `test_an_open_pull_request_moves_only_a_building_task`, `test_a_merge_makes_the_task_done_and_closes_it`, `test_a_pull_request_closed_without_a_merge_also_ends_in_done`, `test_a_closed_pull_request_ends_a_task_only_from_your_qa`, `test_only_the_newest_pull_request_of_a_task_counts`
  - an issue the developer closes in any of the factory's states gets `Done`; a closed issue with no state label is left alone → tier 3 `test_an_issue_the_developer_closed_gets_done`, `test_nothing_else_is_touched`
  - only the owner's issues and pull requests count; the factory's own pull requests and tasks sent back from QA are left alone; a second run writes nothing → tier 3 `test_only_the_owners_pull_requests_and_issues_count`, `test_the_factorys_own_pull_request_is_left_to_the_factory`, `test_nothing_else_is_touched`, `test_a_second_run_changes_nothing`; tier 1 lint (pull requests read without the owner filter; an expression that reads around it)
  - tier 1 runs the lab's own tests once `lab/` has Python code → self-test "a lab test fails"
  - live: the first lab task goes through with the agent started by hand
- [x] S04 — basic B, the runner: n8n hands over a task and gets back done, question or stuck without the developer [xreview] — built and reviewed twice 2026-12-15, the real run open (D040–D048)
  - `POST /tasks` answers at once; the work happens on branch `issue-N`; the branch is pushed; `GET /results/<issue>` and `GET /results` return the verdict → tier 2 `test_a_task_is_accepted_at_once_and_its_work_is_pushed`
  - a second task gets 409; a hanging agent is stopped at the limit (SIGTERM, then SIGKILL to its process group) and reported stuck; a non-owner task gets 403; no secret gets 401 → tier 2 `test_a_second_task_is_refused_while_one_runs`, `test_a_hanging_agent_is_stopped_at_the_time_limit`, `test_an_agent_that_ignores_sigterm_is_killed`, `test_who_may_send_a_task`, `test_bad_input_is_a_400`
  - question, stuck, unreadable output and a crash are reported as such; done without a change is stuck → tier 2 `test_the_agent_can_ask_or_give_up_and_the_runner_reports_it`, `test_done_without_a_change_is_stuck`; unit `tests/runner/test_agent_result.py`
  - when branch `issue-N` already exists (a retry from `Stuck`, a task sent back from `Your QA`), the runner continues on it → tier 2 `test_an_existing_branch_is_continued`
  - every run is stored with start, end, outcome, cost and turns, and survives a restart; a run cut off by a restart becomes stuck → tier 2 `test_every_run_is_stored_and_survives_a_restart`, `test_a_run_left_running_by_a_killed_runner_becomes_stuck`
  - the agent gets no secret and no stranger's comment; the runner's git never uses the developer's git config → tier 2 `test_the_agent_gets_no_secrets`, `test_a_strangers_comment_never_reaches_the_agent`, `test_the_runners_git_ignores_the_developers_git_config`
  - the runner refuses to start without its settings or with an env file others can read → tier 2 `test_the_runner_refuses_to_start_without_its_settings`, `tests/runner/test_runner_script.py`
  - a stalled git command, a process the agent leaves behind and a huge issue number cannot keep a run `running` → tier 2 `tests/runner/test_repo.py`, `test_what_the_agent_leaves_running_is_stopped`, `test_bad_input_is_a_400`
  - the agent runs restricted to its checkout with its own HOME, cannot redirect the runner's git, cannot leak a secret through its answer, and an agent left by a dead runner is stopped at the restart; done with no new commit on a continued branch is stuck → tier 2 `test_the_agent_is_restricted_to_its_checkout`, `test_the_agent_gets_no_secrets`, `test_the_agent_cannot_redirect_the_runners_git`, `test_a_secret_in_the_agents_answer_is_masked`, `test_a_restarted_runner_stops_the_agent_its_predecessor_left`, `test_done_without_a_change_on_a_continued_branch_is_stuck`
  - the agent's prompt is `factory/prompts/agent-task-v2.md` (D048)
  - the self-test rejects the six runner defects in `docs/GATE.md`
  - live: the real agent, run once by hand through the runner, returns a schema-valid verdict with cost and turns
- [x] S05 — basic B, the loop closes: the factory opens the pull request, posts the agent's question, and starts again when the developer answers — built and reviewed 2026-12-15, the live step open (D049–D052)
  - `start-task` hands the oldest approved task to the runner with the newest specification and the owner's comments since it, and sets `Building` only when the runner answered 202 → tier 3 `tests/loop/test_runner_loop.py` (real workflows, real runner, fake agent) `test_the_runner_gets_the_specification_and_only_the_owners_comments`, `test_a_task_waits_while_the_runner_is_down`
  - done → pull request (`issue-N` into `main`, marker, "Closes #N") and `Your QA`; question → comment and `Waiting for you`; owner answer → `Approved` and a new run that includes the answer; stuck → comment with the reason and `Stuck` → tier 3 `test_a_done_task_gets_a_pull_request_and_your_qa`, `test_a_question_waits_for_the_developer_and_the_answer_starts_a_new_run`, `test_a_stuck_task_says_why`, `test_only_the_owners_answer_approves_a_waiting_task`
  - a task the developer sends back from `Your QA` (comment, then `Approved`) runs again with the comments, on the same branch, and no second pull request is opened → tier 3 `test_a_task_sent_back_from_qa_continues_on_its_pull_request`
  - no task stays `Building` for good: a task the runner has no run for, and a done task whose pull request GitHub refuses, end `Stuck` with the reason → tier 3 `test_a_building_task_the_runner_does_not_know_is_stuck`, `test_a_refused_pull_request_makes_the_task_stuck_once`
  - the newest specification is sent, and nothing written before it; the agent's summary cannot close another issue → tier 3 `test_the_runner_gets_the_newest_specification_and_nothing_before_it`, `test_a_done_task_gets_a_pull_request_and_your_qa`
  - tier 1: `Approved` is set by a workflow only on the answered-question path → `test_lint_allows_approved_only_after_the_developers_answer`
  - tier 1: the HTTP Request node calls only the runner (POST /tasks, GET /results/) with the runner's header credential, never a secret in the JSON; the GitHub node never merges and opens pull requests only from `issue-N` into `main` → `test_lint_rejects_the_runners_secret_in_the_json` and four more in `tests/static/test_workflows.py`
  - the self-test rejects the eight new defects in `docs/GATE.md`
  - live: two lab tasks go through with no hand-started agent
  - from here on the factory also builds the factory: at least two factory tasks are written as issues and built by it (candidates: the metrics table of S08, the ntfy push, a change to a workflow's JSON that the developer imports by hand after review)
- [x] S06 — the runner checks the work itself: no change or failing tests means `Stuck`, and the pull request carries the real test result — built and reviewed 2026-12-15, the live step open (D053–D055)
  - tier 2: `no-change` and failing tests (tier 1 or tier 2 of the repository's gate) are reported stuck although the agent says done; the branch is still pushed → `tests/runner/test_checks.py` `test_a_run_whose_checks_fail_is_stuck_but_its_branch_is_pushed`, `test_a_failing_tier_2_makes_the_run_stuck`, `tests/runner/test_tasks.py` (no-change)
  - tier 2: the checks see exactly the commit (no ignored file, no `.venv` the agent left), run without secrets or the model token, stop at their time limit, and are stopped by the next start if the runner dies during them → `test_the_checks_see_only_what_was_committed`, `test_the_checks_get_no_secrets_and_no_model_token`, `test_checks_that_never_end_are_stopped_at_the_limit`, `test_a_restarted_runner_stops_the_checks_its_predecessor_left`
  - tier 2: a change to an existing test, `.github/`, `scripts/` or a file that decides how tests run is flagged; a new test is not → `test_a_change_to_an_existing_test_is_flagged_and_does_not_stop_the_run`, `test_a_change_under_github_is_flagged`, `test_a_new_test_is_not_flagged`, `test_a_new_file_that_changes_how_the_tests_run_is_flagged`, `test_a_change_to_what_the_checks_run_is_flagged`
  - tier 3: the pull request carries the checks' output; failing checks are a `Stuck` comment with the output; a flagged run puts `Flagged` on its pull request and a warning in the body and the comment → `tests/loop/test_runner_checks.py`
  - the self-test rejects the new defects in `docs/GATE.md`
- [x] S07 — a safe agent: the agent runs in a container that reaches the model and nothing else, without a GitHub token [xreview] — built 2026-12-15 (D057), Opus review fixed (D058), the live step open
  - a test inside the container: the model's host answers through the proxy, any other host, a plain HTTP request and a direct connection do not → `tests/runner/test_container.py` `test_the_agents_container_reaches_the_model_host_and_no_other`
  - a test inside the container: no GitHub token or runner secret in the environment, not root, the developer's home and the Docker socket not visible, only the checkout, its git directory and the agent's config mounted, the model token for the agent's container only → `test_the_agents_container_holds_nothing_it_should_not`, `test_the_container_is_started_with_only_the_checkouts_mounted`
  - tier 2 passes with the fake agent run through the same container path: done, question, failing tests, a hang stopped at the limit with its container gone, a container left by a killed runner removed at the next start → the five lifecycle tests in `test_container.py`
  - the self-test rejects the six new defects in `docs/GATE.md`
  - live: one lab task goes through in the container (then the default becomes `container`)
- [x] S08 — metrics: the developer can see what the factory did, per task and in total — built 2026-12-15, the live numbers open (D056)
  - the runner's record per run (status, start and end, cost, turns, checks, flags) gives per task: runs, first-run success, questions, stuck runs, runs the checks refused, flagged, last status, minutes, cost and turns → `tests/runner/test_metrics.py` `test_each_task_is_summed_over_its_runs`, `test_the_totals_add_up`
  - `scripts/factory-metrics.sh [--out docs/METRICS.md]` prints the table and writes the file the report uses → `test_the_table_names_every_task_and_the_totals`, `test_the_command_reads_the_runners_store_and_writes_the_file`
  - the self-test rejects a metric that counts a later success as a first-run success
  - not built: the ntfy push (optional in the plan; the developer polls GitHub anyway)
- [ ] S09 — DROPPED 2026-12-15 by the cut line (D024, D039): S05 was not live by Mon 14 Dec. AI review: each new pull request gets a review against the task's acceptance criteria as a comment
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
