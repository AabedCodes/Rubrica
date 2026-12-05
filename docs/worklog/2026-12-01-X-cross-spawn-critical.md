# X: cross-spawn critical advisory (GHSA-ghv9-86vm-4v8m) fixed in the front-end lockfile

- **Author:** A (@JoudyElGayar)
- **Date finished:** 2026-12-01
- **PR / commits:** PR not opened yet; commit on branch `A/X-cross-spawn-fix` (from `main` at `2ada4cb`)
- **Threats / controls:** T-16, T-18 (vulnerable dependency); C14 (the `npm audit` gate in the `frontend` CI job)
- **Feeds report sections:** §4 (supply-chain remediation: a real finding with before-and-after scans)
- **AI assistance:** Claude Code (desktop app, Claude Opus 5.5) found the cause from the CI failure on #44, ran the checks, made the update with `npm update` and wrote this entry, under A's direction. A decided to accept the admission check's REVIEW.

## What was done

- **The problem:** the `frontend` CI job's `npm audit --audit-level=high` started failing on every PR (seen on #44) because of a **new critical advisory, GHSA-ghv9-86vm-4v8m:** command injection in `cross-spawn` 7.0.0–7.0.6 when spawning batch files on Windows.
- **Where it comes from:** `cross-spawn` 7.0.6 enters only through `eslint` 10.14.0, a development-time lint tool that isn't in the built app.
- **The fix:** `npm update cross-spawn` moved it to **7.1.2**, inside ESLint's declared range (`^7.0.6`), so there's no override and no hand-edited lockfile (3 lines in `frontend/package-lock.json`, written by npm).

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| **Accept the admission check's REVIEW** for `cross-spawn` 7.1.2 (published 2 days ago, under the 14-day rule) | Wait 14 days; ask E to accept the advisory in the audit gate | A's decision. A critical advisory blocks the `frontend` check on every PR, and waiting would run past submission (9 Dec). The 14-day rule guards against a *new release of an established package* being malicious; here the release is a security fix from the package's long-standing maintainer and repository (`moxystudio/node-cross-spawn`, 66 releases since 2014). The risk of staying on 7.0.6 is the higher one |
| Version 7.1.2, not 8.0.0 | 8.0.0 (also 2 days old) | 7.1.x is within ESLint's range, so no override is needed; 8.0.0 would cross a major version |
| A fix on its own branch from `main` | Fold it into #44 | It unblocks every PR and should merge first; it isn't part of A8 |

## Deviations from the plan or `01-interfaces.md`

None. The 14-day admission rule was knowingly overridden for a security fix, recorded here.

## Evidence

- **Before:** `npm audit` reported "9 vulnerabilities (8 moderate, 1 critical)", the critical one being GHSA-ghv9-86vm-4v8m in `cross-spawn` 7.0.0–7.0.6, and `npm audit --audit-level=high` exited 1.
- **Admission check:** `admission_check npm cross-spawn 7.1.2` gave **REVIEW**, "version 7.1.2 published only 2 days ago (< 14)". The source repository is linked, there are 66 releases, and the first release was 2014-06-30.
- **After:**
  - `npm ls cross-spawn` shows `eslint@10.14.0 > cross-spawn@7.1.2`.
  - `npm audit --audit-level=high` **exits 0**; only the known moderate minimatch advisory remains (E's open item).
  - A clean `npm ci --ignore-scripts` from the new lockfile installs 297 packages.
- **Checks:** `make lint` passes. `make test`: Vitest 113 passed; pytest 123 passed, 61 skipped. Playwright (`e2e/`): 3 passed. `make pins`: PASS.

## Open items

- **Remediation log (E):** E keeps `docs/remediation-log.md` and could add a row for this, with before and after taken from the Evidence above.
- **Revisit after the 14-day window:** around 13 Dec, re-run the admission check on 7.1.x to confirm nothing was reported against it.
- **Other failing checks:** the `deps` job (Trivy and OSV over the lockfiles) most likely flagged the same package and should pass after this merges. `secrets` waits on #43; `images-sbom` is a separate image finding in E's area.
