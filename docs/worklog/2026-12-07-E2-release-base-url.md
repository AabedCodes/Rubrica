# E2: APP_BASE_URL for the release service; D's text in report §4

- **Author:** E (@AabedCodes), requested by D (@mahashakshuki)
- **Date finished:** 2026-12-07
- **PR / commits:** this PR; follows #58
- **Threats / controls:** C08, C15; T-30, T-36
- **Feeds report sections:** §4, §5
- **AI assistance:** Claude Code (Claude Opus 5.5): the Compose edit, moving D's text into §4, the SC-51 row, and this report. E ran the deny test.

## What was done

- The `release` service now gets `APP_BASE_URL`, the link base for grade-release emails (#58).
- D's model and dataset text is now report §4.7, and the embedding-model row in §4.1 is marked done.
- E's SC-51 row is complete, including the deny test. It records that the deny rules weren't enforced in E's main working session.

## How

`APP_BASE_URL` is `http://localhost:${WEB_PORT:-8080}`, the address `edge` publishes.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Derive the URL from `WEB_PORT` | fixed port 8080 | 8080 is taken on at least one team machine, which uses `WEB_PORT=18080`; a fixed link would be broken there |
| Keep the `release` placeholder command | point it at `backend.release` | that package has no HTTP entry point yet, and the web app (E4, #64) isn't merged |

## Deviations from the plan or `01-interfaces.md`

none

## CI fix

The `secrets` check failed on a fake test password in an old commit of E4 (#64): CI scans every branch. This PR carries the same `.gitleaksignore` line and remediation row 13 as #64.

## Evidence

`docker compose config` resolves `APP_BASE_URL` to port 8080 by default and to 18080 with `WEB_PORT=18080`.

## Open items

- Replace the `release` placeholder command once the service has an HTTP app.
- §4.7 still needs the hosted model's provider and snapshot ID (C).
