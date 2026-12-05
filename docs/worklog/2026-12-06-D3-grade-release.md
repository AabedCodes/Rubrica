# D3 Audited grade release and Mailpit delivery

- **Author** D (@mahashakshuki)
- **Date** 2026-12-06
- **Branch** `d/d3-grade-release`
- **Threats and controls** T-11, T-24, T-33, C05, C08, C28, C31
- **Feeds report sections** §2, §3, §7
- **AI assistance** Codex implemented the transaction, migration, and regression cases and ran verification.

## What was done

- Release a batch of previously approved grades under the release role with a fresh instructor session for the course.
- Save the final rubric scores, including validated half-point overrides, and record before and after values with the shared hash-chained audit library.
- Build notifications from the roster and assignment records. A completed delivery is recorded independently of grade release.

## How

`release_grades` locks the selected grades in ID order and writes the final scores, status, and audit record in one transaction. The database checks the actor, course, session freshness, approval, and score limits. The service uses the two accepted attempt score maps and rounds their mean down to a half point.

`release_and_notify` sends after the release commits. Concurrent attempts to notify the same grade serialize on its row. A retry can deliver after an SMTP failure without duplicating an approval audit.

## Decisions

| Decision | Alternatives considered | Why |
| --- | --- | --- |
| Store final scores on the proposed grade | Edit the grading attempts | Keeps the original grader output available for traceability and BO2. |
| Deliver after committing grade release | Send inside the release transaction | A failed batch can never send an email. If SMTP succeeds and writing the delivery marker fails, a retry can resend with the same Message-ID. |
| Require the recorded approver's fresh session | Reuse the earlier unguarded release helper | The database now checks the instructor, enrollment, and session for the transition. |

## Deviations from the plan or `01-interfaces.md`

Updated §3.1 and §7 to document final scores, the delivery marker, and the complete score maps expected from the two stored attempts. Existing releases keep their existing state without a final-score snapshot or delivery marker. The web-side approval and the release transition remain distinct.

## Evidence

The PostgreSQL suite covers the release permission boundary, stale re-authentication, course isolation, batch rollback, half-point scoring, preserved attempt scores, a single audit on retry, and retry after a synthetic SMTP failure.

The isolated PostgreSQL run reported 246 passed and 3 skipped. Ruff and the pin check passed.

## Open items

Authenticated HTTP wiring and live approval-to-Mailpit evidence depend on the shared app and identity work. Draft acceptance, grade-change decisions, manual-grade release, and D6 routes remain follow-up work.
