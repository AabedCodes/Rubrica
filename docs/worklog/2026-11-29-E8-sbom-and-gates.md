# E8: SBOM, AI-BOM, scanning gates; E12: image remediation

- **Author:** E (@AabedCodes)
- **Date finished:** 2026-11-29
- **PR / commits:** this PR (stacked on #33, the mistune fix)
- **Threats / controls:** T-15, T-16, T-17, T-19, T-30, T-36 · C14, C15, C16 · R9, R11
- **Feeds report sections:** §4 (SBOM, scans, remediation summary, drill tooling), §5.2 (CI gates)
- **AI assistance:** Claude Code (Claude Opus 5.5) wrote all files and ran the scans, under E's direction

## What was done

- **`scripts/supply_chain.sh`**, one entry point for `make scan`, `make sbom` and CI:
  - `deps`: Trivy and OSV-Scanner over both lockfiles;
  - `images`: build and Trivy-scan all 13 Compose images;
  - `sbom`: CycloneDX for the lockfiles and every image;
  - `secrets`: gitleaks over the full history.

  All three scanners run as digest-pinned images: Trivy 0.76.2, OSV-Scanner v2.7.1, gitleaks v8.30.1.
- **`scripts/scan_gate.py`** fails on High or Critical findings (for images, only those with a fix) unless they're accepted in `security/accepted-findings.toml` with a justification and an expiry date. An expired acceptance fails.
- **`aibom/aibom.cdx.json`**, maintained by hand, covers what scanners can't see:
  - the embedding model (pinned revision, SHA-256, licence);
  - the hosted model (pending C10);
  - the datasets: seed, canaries, team course material, and runtime untrusted sources;
  - the MCP server (tool-list hash pending C2);
  - the provider service.

  **`scripts/merge_sbom.py`** merges it with the scanner SBOMs, recording each component's source (which lockfile or image). Today that's 612 components plus 1 service.
- **`scripts/am_i_affected.py NAME [SPEC]`** (and `make affected NAME=... SPEC=...`) answers the advisory drill's question 1 from the SBOM, including where each component is used.
- **`scripts/check_models.py`**: the model lock must pin a 40-hex revision, safetensors weights and SHA-256 hashes; no pickle-capable model file may exist anywhere in the repo; `--dir` reuses D's runtime verifier.
- **`scripts/check_admission.py`**: a PR that adds or bumps a *direct* dependency must contain that package's admission-check output. Transitive changes are listed for the reviewer.
- **New CI jobs:** `secrets`, `deps`, `models`, `admission` (PRs only) and `images-sbom` (uploads the `sbom` artifact).
- **E12 image fixes** (remediation log row 8):
  - python:3.13-slim re-pinned to the current build, with Debian security updates applied;
  - pip removed from the runtime images;
  - new `deploy/db.Dockerfile` (pgvector 0.8.7-pg18 plus Debian updates, `gosu` removed);
  - Mailpit v1.33.1;
  - squid 6.6 on Ubuntu 24.04 LTS (24.10 is end of life).

  The result is 0 fixable High/Critical findings across all images.
- Three more OSV-only advisories (torch, transformers) accepted with reasons, and one gitleaks false positive allow-listed (rows 7 and 9).

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Trivy for SBOM and vulnerabilities; OSV-Scanner as a second source | cyclonedx-py, cyclonedx-npm, pip-audit | no new Python or npm dependencies; one tool covers lockfiles and images; OSV found 3 advisories Trivy missed |
| Scanners as pinned container images | install binaries in CI | same versions locally and in CI; pinned by digest (C16) |
| Accepted findings in TOML, not YAML | YAML, as in the plan | Python reads TOML with the standard library (`tomllib`); D already uses TOML for `models.lock` |
| Admission gate on direct dependencies only | every transitive package | one `torch` bump brings dozens; a person chooses only direct dependencies; transitive changes are listed for review |
| Apply Debian security updates in the image builds | wait for upstream rebuilds | the newest pgvector build still had 33 fixable High/Critical; the trade-off (this layer isn't byte-reproducible) is recorded, and the SBOM records each build's exact package versions |
| Remove pip and gosu instead of patching them | upgrade them | neither is used at runtime; removing them removes the findings and some attack surface |
| squid `6.6-24.04_edge`, an 11-day-old build | 14-day rule; the year-old `_beta` (7 fixable High) | an exception for a security rebuild: pinned by digest and scanned clean; recorded here |
| Mailpit v1.33.1, not v1.34 | the newest version | v1.34 is 12 days old (14-day rule); v1.33.1 scans clean |

## Deviations from the plan or `01-interfaces.md`

- No pip-audit (OSV covers the same database) and no ModelScan (no pickle files can be loaded at all: CI forbids them and the loader refuses them).
- The `db` service is now built from `deploy/db.Dockerfile` instead of using the upstream image directly.
- Still to update on the B1 branch once #27 merges: the test database image in the `Makefile` (`TESTDB_IMAGE`) and in the CI `db-tests` service still use pgvector 0.8.1. It's test-only and not deployed, but should be bumped to 0.8.7.

## Evidence

- Locally on 29 Nov:
  - `supply_chain.sh deps`: PASS (all remaining Highs accepted with reasons);
  - `secrets`: no leaks;
  - `images`: PASS (0 fixable High/Critical);
  - `sbom`: 612 components.
- `make up`: every service healthy. `egress_smoke.sh`: 39 ok, 0 FAIL.
- `am_i_affected transformers "<5.3.0"`: **affected**, used in `backend/uv.lock` and the `rubrica-ingestion` image.
- Unit tests: `tests/unit/test_supply_chain_scripts.py`, 14 tests.

## Open items

- E16: practice drill using `make affected`.
- T-30 and T-15 verification tests, once #27 (the framework) merges.
- Make the new jobs required checks once this PR is green on `main`.
- Maha evaluates transformers 5.x before the acceptances expire on 9 Dec.
