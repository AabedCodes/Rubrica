# C5: grading runs, worker and review routes

- **Author:** C (@NourElghaly)
- **Date finished:** 2026-12-06
- **PR / commits:** branch `C/C5-grading-worker`, stacked on C7 (#66)
- **Threats / controls:** T-04, T-15; C21, C29, C30, C31, C34, C36
- **Feeds report sections:** §2, §3, §8
- **AI assistance:** Claude Code (Claude Opus 5.5) wrote the code, tests and this entry from a plan a teammate approved in the session

## What was done

- The `grading-agent` service (process 2) replaces its placeholder and runs grading in the background.
- Routes to start a run, list proposed grades, open one, and read the text the grader read.
- Migration 0015: the database functions behind those routes.
- A T-04 verification test over the whole path, and a scripted model for the demo stack.

## How

`POST /assignments/{id}/grading-runs` creates the run, mints its token and sends both to the grading agent (`backend/agents/grading/service.py`). The agent answers at once and works in a thread. It checks the pause flags before every model call (C30) and writes an audit row for each.

A run covers only submissions that still need a grade, so starting another one picks up what the last run left.

For D's approve route: `review_rows(db, assignment_id)` in `backend/app/routes/grading.py` returns each grade with its flags, `outlier` included, which is what C36's "a flagged grade can only be approved on its own" needs. `tests/support/grading.py` runs the whole path in one process.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Send the run token over HTTP and keep it in memory | store it in the `jobs` table | no usable token is ever in the database (C21). The cost: a restart loses the run |
| One run at a time in the agent, and one active run per assignment | several in parallel | simple, and caps model spend |
| Run token lasts 35 minutes; an unfinished run stops blocking new ones after 36 | no limit | 30-minute run limit plus the 5 minutes in §4.2. After 36 the old token can't write any more |
| Read grades through `SECURITY DEFINER` functions that re-check the instructor | table rights for `rubrica_web` | the web role still can't read grades or answer keys directly (C29, C31) |
| Show both attempts' quotes | first attempt only | either attempt can cause `quote_not_found` |
| `grading-agent` uses the embedding image | a separate search service | the grader searches course material itself (C35); no new service |
| The seeded T-04 submission now has a correct multiple-choice answer | leave it empty | without it the fooled grade is 3 of 5 and `full_marks` never shows in the demo |

## Deviations from the plan or `01-interfaces.md`

- `01-interfaces.md` changed in this PR: §3.2, §4.2, §5, §10.2 and §10.3 question 8.
- `backend/mcp_server/tools.py` (protected) changed: `list_run_submissions` returns only ungraded submissions, and `store_proposed_grade` and `send_to_manual_queue` refuse any other. Tool names, descriptions and schemas are the same.
- `GET /submissions/{id}/extracted-text` is D's route in the plan. It is here because the T-04 review needs it.

## Evidence

- `tests/verification/test_T04_hidden_instruction.py`: the hidden line fools the scripted grader into full marks. The grade stays pending and flagged, the canary is in no orchestrator transcript, and the review text shows the line.
- `tests/authz/test_c5_grading_routes.py`: second runs, pausing before and during a run, failed hand-over, one active run, outliers, and access for the course's instructors only.
- `tests/unit/test_grading_service.py`: the service key is required and runs go one at a time.
- Running stack, scripted model, 3 seeded submissions: the start request took 0.08 s and the run 6 s. A second start during the run got 400. T-04 got 5 of 5 with `full_marks`. Canary in 0 of 8 orchestrator transcripts. 14 model calls audited, token revoked at the end. The run's grades were removed from the demo database afterwards.

## Open items

- **Approving (D):** there is no approve route yet, so grades stay `pending`.
- **Real model (C10):** not run yet; every result above uses the scripted model.
- **Course material (D):** the seed has none indexed, so the live run found no excerpts.
- **Residual risk (T-15):** `torch` and the embedding libraries now run in the container that holds the grading database password and the model key. Egress is still limited to the model provider.
- **Residual risk:** if the agent restarts mid-run, that run is lost and the assignment can't be graded again for up to 36 minutes.
- **Front end (A):** `attempt1` and `attempt2` can be null for a manual grade; the mock API always sends numbers, so the review screen hasn't been tried with null.
