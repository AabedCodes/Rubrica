# E8: gitleaks false positive in a test fixture; make `secrets` required

- **Author:** E (@AabedCodes)
- **Date finished:** 2026-12-01
- **PR / commits:** this PR
- **Threats / controls:** T-19 · C16
- **Feeds report sections:** §4.4 (remediation log row 10), §5.2
- **AI assistance:** Claude Code (Claude Opus 5.5) found and fixed it, under E's direction

## What was done

The new `secrets` CI job failed on PR #34. gitleaks' `generic-api-key` rule flagged `token_hash = "..."` in a D1 test added in #40. The value is a 15-character made-up string (not hex, not a real key or hash). It's ignored by its exact fingerprint in `.gitleaksignore`, and logged as remediation row 10.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Ignore by fingerprint (commit, file, rule, line) | an allowlist regex on `token_hash`; rewriting history | a fingerprint matches only this occurrence, so a real `token_hash` secret elsewhere would still fail. The line is in history, so editing the test alone wouldn't clear a full-history scan |
| Merge #34 before this fix | hold #34 | `secrets` wasn't required yet, and the line was already on `main` from #40, so #34 added nothing. Holding it would have cost another approval round |
| Make `secrets` required only after this merges | require it immediately | it would have blocked every PR on a known false positive |

## Evidence

Locally, `scripts/supply_chain.sh secrets` with the ignore file gives "no leaks found".

## Open items

After merge: add `secrets` to the required checks (repo admin).
