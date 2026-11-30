# D1 pgvector test image pin

- **Author** D (@mahashakshuki)
- **Date finished** 2026-12-01
- **PR / commits** Local follow-up to #27 and #34
- **Threats / controls** C16, C31
- **Feeds report sections** §3, §9
- **AI assistance** Codex updated the pin and ran the database tests.

## What was done

- Updated the PostgreSQL 18 test service to the pgvector 0.8.7 digest from #34.

## How

The B4 GitHub Actions database job uses the pinned upstream image.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Use the same upstream digest as #34 | Keep pgvector 0.8.1 for tests | Tests now exercise the extension version used by the updated deployment. |

## Deviations from the plan or `01-interfaces.md`

None.

## Evidence

The B4 suite on pgvector 0.8.7 passed 34 tests with two expected enrollment failures. All 36 passed when the #26 fix was applied and its expected-failure marks were removed.

## Open items

Land the enrollment fix before removing those expected-failure marks from #27.
