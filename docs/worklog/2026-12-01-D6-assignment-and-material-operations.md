# D6 Draft assignments and material uploads

- **Author** D (@mahashakshuki)
- **Date finished** 2026-12-01
- **PR / commits** Local follow-up
- **Threats / controls** T-14, C04, C10, C29, C31
- **Feeds report sections** §2, §3, §9
- **AI assistance** Codex wrote the migration, application code, tests, and documentation.

## What was done

- Added scoped assignment listing and draft creation, plus PDF upload storage and parser job submission.

## How

A verified course context supplies course and uploader IDs. Material metadata and the queued job write together, and the worker can only see the job after the upload is stored.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Use the 10 MB parser bound for PDF uploads | Introduce another upload cap | One bound applies at both the upload and isolated parsing steps. |

## Deviations from the plan or `01-interfaces.md`

This entry covers operations behind the authenticated API. The HTTP routes, rubric and answer-key operations, and membership middleware still need integration.

## Evidence

The database regression covers cross-course denial, draft visibility, derived uploader metadata, and the queued job payload.

## Open items

Connect the operations to Person E’s auth middleware and run B’s T-14 test through the HTTP endpoint.
