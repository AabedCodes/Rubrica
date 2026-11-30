# D1 Platform grants and audit chain

- **Author** D (@mahashakshuki)
- **Date finished** 2026-12-01
- **PR / commits** Local follow-up
- **Threats / controls** C11, C21, C30, C31
- **Feeds report sections** §2, §3, §9
- **AI assistance** Codex wrote the migration, application code, tests, and documentation.

## What was done

- Scoped grants for sessions, hashed tokens, alerts, and controls. MCP delegates now require course enrollment.

## How

The database serializes audit inserts with a row lock on an owner-only head. Citation snapshots append an event in the same transaction.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Canonical PostgreSQL JSONB text in UTC | Application-side JSON and hash calculation | All writers share one representation and the runtime roles keep append-only access. |

## Deviations from the plan or `01-interfaces.md`

Older events keep their payloads and are rechained in timestamp and ID order. The database owns timestamps on new events.

## Evidence

PostgreSQL 18 and pgvector 0.8.7 tests cover membership, token scope, sessions, alerts, control writes, and audit rollback.

## Open items

Person E still owns the verifier CLI and the app identity routes. Person B can remove the two strict xfails after this migration lands.
