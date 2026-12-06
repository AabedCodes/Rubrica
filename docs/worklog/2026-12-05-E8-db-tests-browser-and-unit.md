# E8: db-tests runs the browser-layer tests and the DB unit tests

- **Author:** E (@AabedCodes), requested by A (@JoudyElGayar)
- **Date finished:** 2026-12-05
- **PR / commits:** this PR
- **Threats / controls:** T-09, T-10 (A8 browser layer), T-32 / C11 (E6 audit library), C32 (E5 capability tokens)
- **Feeds report sections:** §3 (verification evidence), §7 (CI pipeline)
- **AI assistance:** Claude Code (Claude Opus 5.5): the workflow and Makefile edits and this report.

## What was done

- The `db-tests` CI job now installs Node 22, the front end's packages (`npm ci`) and Playwright's Chromium, so A's T-09/T-10 browser-layer tests (#44) run instead of skipping.
- `db-tests` now also runs `tests/unit`: the DB-backed unit tests from #49 (audit library) and #50 (capability tokens) skipped in the `test` job, which has no database.
- `-rs` added so any remaining skip is listed with its reason in the job log. `make verify` runs `tests/unit` too, matching CI.

## How

Same install as the `frontend` job (same pinned `actions/setup-node`, `npm ci --ignore-scripts`). Chromium comes from `npx --no-install playwright install --with-deps chromium`, so its version follows `@playwright/test` 1.65.1 in `frontend/package-lock.json`; `--no-install` stops npx from fetching an unpinned Playwright. The job timeout goes from 15 to 25 minutes for the production build and browser.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Add Node and Chromium to `db-tests` | separate `browser-tests` job | the browser tests record into the same verification results file and coverage check; one job keeps one report |
| Run all of `tests/unit` in `db-tests` | only the DB unit test files | new DB unit tests are picked up without editing CI; the non-DB ones add a few seconds |
| `--with-deps` | install system libraries by hand | Playwright's own list matches its browser build on Ubuntu 24.04 |

## Deviations from the plan or `01-interfaces.md`

none

## Evidence

- Local run against a throwaway pgvector DB: `pytest tests/unit tests/authz tests/verification`: 245 passed, 3 skipped (2 browser tests without front-end packages locally, 1 network test). CI on this PR is the first run with Chromium.
- `check_pins`: PASS; workflow YAML parses.

## Open items

- The Playwright browser download isn't hash-pinned (it follows the pinned npm package). Accepted for CI only; nothing from it ships.
