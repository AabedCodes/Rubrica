# X: unblock CI for every open PR (cross-spawn, Mailpit, coverage gate)

- **Author:** E (@AabedCodes), with A's commit (@JoudyElGayar)
- **Date finished:** 2026-12-05
- **PR / commits:** this PR; includes 5152266 (cherry-pick of A's PR #45)
- **Threats / controls:** T-15, T-18, C14; B8 coverage gate
- **Feeds report sections:** §3 (verification evidence), §7 (supply chain), §8 (residual risk)
- **AI assistance:** Claude Code (Claude Opus 5.5): diagnosis of the CI failures, the Mailpit Dockerfile, the `--report-only` flag and its tests, this report. A's commit is unchanged.

## What was done

- All 8 open PRs failed the same required checks for reasons on `main`, not in their own code. This PR fixes the three shared causes in one change, because each fix alone would still fail on the others.
- `deps`/`frontend`: cross-spawn bumped to 7.1.2 (A's PR #45, cherry-picked; #45 can close once this merges).
- `images-sbom`: Mailpit now built from `deploy/mailpit.Dockerfile` (pinned v1.34.1 + Alpine security updates).
- `db-tests`: `scripts/check_coverage.py --report-only`, passed by CI on pull requests. Pushes to `main` still enforce.

## How

- The coverage gate became blocking at the 4 Dec freeze with 25 required threats still missing tests. Those tests arrive through PRs (e.g. A's #44 adds T-09/T-10), so a blocking gate on PRs blocked its own fixes. CI now adds `--report-only` when `github.event_name == 'pull_request'`; the gap table is still printed and uploaded with the verification report. Metadata errors (unknown threat or control IDs) still fail on PRs.
- Mailpit follows the `db.Dockerfile` pattern: pinned base digest, `apk upgrade --no-cache` layer, Compose `build:` instead of `image:`.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| One combined PR | Separate PRs per fix | each fix alone stays red on the other required checks, so none could merge |
| Patch Mailpit with `apk upgrade` | Pin `edge` tag; accept the CVEs until expiry | v1.34.1 (latest release) still vulnerable; `edge` is unreleased; the fixes exist in Alpine |
| Report-only coverage on PRs, enforced on `main` | Push the freeze date; drop the check from `db-tests` | keeps the gap list visible on every PR and keeps `main` honest; a red `main` run shows exactly what's still missing |

## Deviations from the plan or `01-interfaces.md`

The plan said coverage fails CI from the 4 Dec freeze. It now fails only on `main` pushes, not on PRs. `01-interfaces.md` unchanged.

## Evidence

- `tests/unit/test_check_coverage.py`: 7 passed (new: `--report-only` returns 0 past the freeze; metadata errors still return 1).
- Trivy 0.76.2 over the built `rubrica-mailpit`: 0 fixable High/Critical (alpine and gobinary). Container healthy as uid 65534.
- `python scripts/check_pins.py .`: PASS. Remediation log rows 11 and 12.

## Open items

- After this merges, every open PR merges `main` into its branch to re-run CI.
- `main` CI stays red on coverage until the 25 missing threat tests land (owners listed in the job output).
- #51 still needs the admission-check output for `mcp` in its description; #44 needs `main` merged (it predates the `.gitleaksignore` from #43).
- Mailpit's upgrade layer isn't byte-reproducible (same trade-off as the db image); the SBOM records each build.
