# D3: Web half of grade approval (`POST /proposed-grades/approve`)

- **Author:** D (@mahashakshuki)
- **Date finished:** 2026-12-07
- **PR / commits:** PR not opened yet; branch `d/D3-approve-web` (from `main` at `4d93d0f`)
- **Threats / controls:** R10, C05, C28, C36
- **Feeds report sections:** §2 (C05 row), §3
- **AI assistance:** Claude (Claude Opus 5.5, claude.ai agent session) wrote `backend/app/grade_approval.py`, its tests and this entry.

## What was done

- Added `backend/app/grade_approval.py` · `approve_grades`. It marks the requested grades `approved` as `rubrica_web`, then calls the release service to release them with the instructor's score changes, and returns `{released}` as §10.2 asks.
- Added `tests/authz/test_d3_approval.py`: 3 database tests.

## How

**Checks before anything changes.** The request must be 1–200 unique IDs, and every score change must be for a listed grade. Every grade must exist in the caller's course (RLS hides others, giving `not_found`). It must be `pending`, or already `approved` by this instructor. A flagged grade is refused in a batch (C36).

**Approve.** One web transaction sets `approved` only where the row is still `pending`. The 0003 policy limits that change to the session's own instructor. If another request changed a row in the meantime, the whole approval is refused.

**Release.** The function calls `release(context, session_id, items)`. The web container only holds `rubrica_web`, so it can't release itself. The route passes a client for the release service's `POST /internal/release-grades`, which is in Omar's #66. The release service re-checks re-authentication, the course and every score (migration 0011).

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Approve, then release, in two transactions | One transaction across both roles | They're different database roles in different containers; one transaction isn't possible |
| A refused release leaves grades `approved`, and calling again with the same IDs retries | Roll approved grades back to `pending` | The web role can't move a grade back (0003 policy). Approved grades are invisible to students, so retrying after re-authenticating is safe and simple |
| `release` is a required parameter | Default to the in-process function | `session()` refuses a role the container doesn't hold, so an in-process default would fail in production anyway. Making it required means the route can't forget the service call |
| Check C36 on the web side as well | Leave it to the release service | Refusing before approving avoids leaving a batch half-approved |

## Deviations from the plan or `01-interfaces.md`

None. The HTTP route isn't in this PR; it's a thin wrapper once E4 (#64) and the release service app (#66) are merged.

## Evidence

`pytest tests` gives 268 passed, 3 skipped (PostgreSQL 16 locally). `ruff check` and `ruff format --check` are clean.

| Test | Shows |
|---|---|
| `test_requests_are_checked_before_anything_changes` | empty or duplicate IDs, a change for an unlisted grade, a flagged grade in a batch, another course's instructor and a student are all refused. Nothing is approved and no email is sent |
| `test_refused_release_leaves_grades_approved_and_retry_releases` | an expired re-auth leaves the grade `approved`, not visible. A retry with a fresh session releases it and emails the roster address. A third call is refused |
| `test_flagged_grade_alone_with_a_score_change` | a flagged grade on its own, with an instructor change, is released with the changed total |

## Open items

- Omar (E4 and #66): wire `POST /proposed-grades/approve`. Verify re-auth, call `approve_grades` with a client for `POST /internal/release-grades`, and map `ReleaseRefused.code` to the §10.1 status.
- Most of D's other routes (rubric and answer-key editing, replacing a submission, material parse status, blog listing and indexing, the manual queue) need new web-role grants, so they need a migration. Its number depends on Omar's unmerged 0012–0015, so it waits until those merge.
