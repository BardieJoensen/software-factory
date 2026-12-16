# Factory metrics

From the runner's record: one line per task, summed over its runs.

| Task | Title | Runs | First run done | Questions | Stuck | Checks refused | Flagged | Last run | Minutes | Cost | Turns |
|---|---|---|---|---|---|---|---|---|---|---|---|
| #1 | A healthy sample data set | 1 | yes | 0 | 0 | 0 | no | done | 2.4 | $0.13 | 11 |
| #3 | Scenario: The database dump is empty | 1 | yes | 0 | 0 | 0 | no | done | 2.0 | $0.07 | 14 |
| #4 | Scenario: the database dump is cut off halway | 1 | yes | 0 | 0 | 0 | no | done | 2.1 | $0.08 | 12 |
| #5 | Scenario: the SQLite file is corrupt | 1 | yes | 0 | 0 | 0 | no | done | 2.2 | $0.09 | 11 |
| #6 | Scenario: a file was changed after the hash list was written | 1 | yes | 0 | 0 | 0 | no | done | 2.1 | $0.09 | 14 |
| #9 | Command line: List the scenarios and build one | 3 | no | 0 | 2 | 0 | no | done | 1.2 | $0.24 | 43 |

- Tasks: 6, runs: 8, last run done: 6 of 6
- Done at the first run: 5 of 6
- Questions: 0; stuck runs: 2, of them refused by the runner's checks: 0; flagged tasks: 0
- Cost: $0.71 in all, $0.12 per task; turns: 105; agent time: 12 minutes, 2.0 per task
