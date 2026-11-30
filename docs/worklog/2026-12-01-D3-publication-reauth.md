# D3 Re-authenticated publication

- **Author** D (@mahashakshuki)
- **Date finished** 2026-12-01
- **PR / commits** Local follow-up
- **Threats / controls** C04, C05, C11, C28
- **Feeds report sections** §2, §3, §9
- **AI assistance** Codex wrote the migration, application code, tests, and documentation.

## What was done

- Added material and assignment publication operations under the existing release role.

## How

Publication verifies the stored instructor session and enrollment before writing. Assignment publication requires a rubric. Material publication requires indexed chunks and publishes those chunks in the same transaction.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Check the database session on each publication | Treat a request timestamp as proof | The session and enrollment are locked for the authorized write. |

## Deviations from the plan or `01-interfaces.md`

This entry covers publication operations and uses the five-minute re-authentication window and thirty-minute idle threshold from the shared plan.

## Evidence

The PostgreSQL test exercises expired and cross-course sessions, successful transitions, repeated publication, index visibility, and chained audit records.

## Open items

The internal HTTP endpoint, grade release, score overrides, and Mailpit delivery still need work.
