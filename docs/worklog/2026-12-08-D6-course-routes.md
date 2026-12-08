# D6, D7, B3: course routes and the route authorization matrix, with T-26

- **Author:** B (@omaaryouussef), covering D's D6 and D7 routes, E's audit view and T-26 test, and B's B3
- **Date finished:** 2026-12-08
- **PR / commits:** branch `B/D6-course-routes`, on top of `C/E9-limits-and-tests`
- **Threats / controls:** T-01, T-14, T-26, T-27; C03, C04, C10, C11, C20, C24, C28, C29, C31, C36
- **Feeds report sections:** §2, §3, §7, §8
- **AI assistance:** Claude Code (Claude Opus 5.5) wrote the code, tests, docs and this entry. The user asked it to carry out its recommended plan without stopping for approval, so a person needs to review this PR with care. D (Maha) owns D6 and D7 and wasn't asked first.

## What was done

- The §10 routes that were missing: assignments, rubrics, answer keys, publishing, submissions, materials, blog, manual queue, audit view and CSV export.
- An "Accept answer key" button for instructors. Grading uses only accepted keys, and the screen had no way to accept one.
- Upload limits for T-26: 20 uploads an hour per user, 4 at once.
- B3: one test that calls every API route as each kind of user and fails when a new route isn't listed.
- T-26's test, and the HTTP half of T-27's.

## How

- `backend/app/routes/assignments.py`, `content.py` and `oversight.py` hold the routes; `backend/app/uploads.py` reads forms.
- Migration `0018_course_routes.py` adds `SECURITY DEFINER` functions for `rubrica_web`. Each re-checks enrollment, so the web role gets no new table rights (C31).
- Publishing, accepting a key and manual grades go through the release service.
- An upload's body is read only after the access check. FastAPI's own form parameters would read it first.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Resolving a manual-queue item needs re-auth | follow the old §10 text | it releases a grade (C28) |
| A saved key stays a draft, and grading keeps the old key until the new one is accepted | replace the key on save | the key decides objective marks |
| Saving a rubric deletes the key; a published rubric is fixed | keep the key | criterion IDs change |
| A submission can't be replaced once graded, queued, or during a run | always replace | the grade would describe other text |
| An unread PDF waits for a later run; an unreadable one goes to the manual queue | grade the typed part only | part of the answer would be ignored |
| A typed answer and a PDF are graded together | the PDF text replaces the typed text | the same |
| Uploaded file names aren't kept | store them | they are untrusted text and could hold a name |

## Deviations from the plan or `01-interfaces.md`

§3.1, §10 and the open questions in §10.3 (2 to 5) are updated in this PR; D and E own those sections. `open_manual_item` audit rows aren't written, because the queue has no per-item route.

## Evidence

- Full backend suite: 526 passed, 3 skipped, 1 expected failure (FINDING-C11-01). Two of the skips are the browser tests, which run in CI. Front end: typecheck, lint and 113 tests pass in the pinned Node 22 image.
- `scripts/check_coverage.py` passes: every Critical and High threat has a verification test.
- `tests/authz/test_b3_routes.py` covers every route for a signed-out caller, a student, and an instructor of another course.
- Running stack with the scripted model, over HTTP: create, rubric, key, accept (refused without re-auth), publish, submit a typed answer with a PDF, grade, approve. The student saw no grade before the release and 3 / 5 after it. One email reached Mailpit. Material upload and publish, the blog and the CSV export worked. The audit view showed an intact chain, and students got 403 for the key and the audit view.
- The grades, assignment, blog, materials, manual-queue and audit screens were opened against the real API. That check found the "Submit again" form still showing after a release; it's now hidden.
- The seeded materials have no search chunks, so the chat agent can't find them. The demo has to upload its material, as the script says.

## Open items

- D should confirm the decisions above.
- BO3 can't measure time spent on manual-queue items without `open_manual_item`.
- No route changes a draft assignment's due date.
- The upload counters are in memory, so a restart of `web` resets them.
