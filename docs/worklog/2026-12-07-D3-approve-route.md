# D3: approve route and T-31

- **Author:** B (@omaaryouussef), on D's approval code
- **Date finished:** 2026-12-07
- **PR / commits:** branch `B/D3-approve-route`, stacked on E10 (#70); includes D's commit from #69
- **Threats / controls:** T-31; R10, C02, C05, C28, C29, C36
- **Feeds report sections:** §2, §3
- **AI assistance:** Claude Code (Claude Opus 5.5) wrote the route, its tests, the T-31 test and this entry from a plan a teammate approved in the session. `backend/app/grade_approval.py` is from #69

## What was done

- `POST /proposed-grades/approve`, in `backend/app/routes/grading.py`. An instructor can now release grades, with changed scores if needed, and students get the email in Mailpit.
- The T-31 verification test.

## How

The route needs a fresh re-auth code. It checks the whole request, then calls D's `approve_grades`, which marks the grades approved and asks the release service to release them. The release service checks re-authentication, the course and the scores again.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Check every score before approving | leave it to the release service | `approve_grades` can't undo an approval, so one bad score would leave a grade approved but not released |
| Check flags with `review_rows` | the stored flags, as `approve_grades` does | `outlier` isn't stored, so an outlier could be approved in a batch (C36) |
| All grades in a request belong to one course | allow several | re-auth and release work for one course at a time |

## Deviations from the plan or `01-interfaces.md`

- `01-interfaces.md` §10.2 now gives the 1 to 200 limit and what happens when the release service can't be reached.
- The plan gave D this route. D asked B to add it, in #69.

## Evidence

- `tests/authz/test_d3_approve_route.py`: one grade, a batch, a changed score, bad scores, flagged grades and outliers, access, and a retry after an outage.
- `tests/verification/test_T31_stale_session.py`: a 6-minute-old re-auth is refused by the web app and by the release service.
- Running stack, scripted model: 3 submissions graded. Approving all three together was refused because the T-04 grade was flagged. The two others were released together, and the T-04 grade on its own after its total was lowered from 5 to 2.5. 3 emails reached Mailpit; the one opened had no canary text. Test grades were removed from the demo database afterwards.

## Open items

- **Front end (A):** the review screen can't retry a grade left `approved` after an outage.
- **Student view (D):** `GET /assignments/{id}/my-submission` isn't built, so students can't see the grade on their page yet.
