# §4 Supply-chain remediation (draft)

Owner: E; D contributes the models and datasets parts. Updated 8 Dec 2026 from the remediation log and worklogs. `TODO` marks every gap.

## 4.1 What we depend on and how it is pinned

| Component class | How it's pinned | Gate | Status |
|---|---|---|---|
| Python packages | `backend/uv.lock` (hashes), `uv sync --frozen` | CI `lint`/`test` fail on a stale lock | done |
| npm packages | `frontend/package-lock.json`, `npm ci --ignore-scripts` | `pins` and `frontend` jobs | done |
| Container images | `image: name@sha256:…` and `FROM …@sha256:…` | `scripts/check_pins.py` (CI `pins`) | done (python, node, uv, pgvector, squid, mailpit) |
| CI actions | full commit SHA plus version comment | `check_pins.py` | done |
| Embedding model `BAAI/bge-small-en-v1.5` | exact revision plus SHA-256 in `aibom/models.lock`, `.safetensors` only | `check_models.py` (CI `models`) | done (revision `5c38ec7c…`, see 4.7) |
| Hosted model | provider snapshot ID in the AI-BOM | review | no provider in use: no keys, so a scripted model answers |
| Coding assistants | `CLAUDE.md`, `.claude/settings.json`, review gate | see §5 | done |

## 4.2 Package admission (C14, T-16)

`scripts/admission_check.py` checks three things before any package is added:
- **Exists:** catches hallucinated names.
- **Not a lookalike:** edit distance ≤ 2 from a known package (`scripts/known_packages.txt`) needs review.
- **Credible history:** ≥ 90 days old, ≥ 5 releases, linked source repository. A pinned version younger than 14 days needs review.

Evidence so far:
- `pytest 9.2.0`, `ruff 0.17.4` and their 5 transitive packages: PASS (output in PR #1).
- Misspelled name `reqeusts`: FAIL, "does not exist … did you mean: requests?" (we constructed this by misspelling a real package, which E7 allows).
- `ruff 0.17.6`, 3 days old at the time: we chose `0.17.4` because of the 14-day rule.
- The T-16 test checks an invented name and a misspelled one; both fail.

## 4.3 SBOM and AI-BOM

CycloneDX for the Python and npm lockfiles and each image, merged with `aibom/aibom.cdx.json`. CI's `images-sbom` job builds it and uploads it as an artifact; `make sbom` produces the same file locally. On 29 Nov it held 612 components. `scripts/am_i_affected.py` searches it.

## 4.4 Scan results and remediation log summary

Trivy, OSV-Scanner, `npm audit` and gitleaks run in CI. [`docs/remediation-log.md`](../remediation-log.md) has 14 findings; the spreadsheet version is in [`docs/matrix/`](../matrix/rubrica-matrix.xlsx).

**Before and after:** mistune 3.1.3 had 8 High findings. Upgrading to 3.3.4 removed them. The Python lockfile went from 12 High to 4 ([before](../remediation/2026-11-29-mistune-before.json), [after](../remediation/2026-11-29-mistune-after.json)); the other 4 were in transformers, and the upgrade to 5.22.0 removed them.

**Closed on 9 Dec:** PYSEC-2026-139 in torch, by upgrading to 2.14.1, which the scanners no longer flag. The affected `.pt2` loader is unchanged upstream, so our real protection is that we never load `.pt2` files. No acceptances remain.

Two findings from our own pipeline:

| Finding | Source | Severity | Decision | Change | Verification |
|---|---|---|---|---|---|
| `web` container could reach the internet (it was on the NATed `public` network to publish its port) | CI `compose-smoke` | High (T-19 blast radius, exfiltration route from the service holding session and TOTP secrets) | isolate | PR #1, commit 83c3ad4 (no-NAT ingress network) | `compose-smoke` green |
| The same fix doesn't hold on Docker Desktop: `web` and Mailpit still had egress | local `make up` plus `egress_smoke.sh` | High | isolate | edge reverse proxy owns the published ports; `web` and Mailpit are internal-only | `egress_smoke.sh` locally and in CI |

## 4.5 Blast radius per service

Taken from `deploy/docker-compose.yml`. Use this table to answer "who is affected and what could they reach" in the drill. Database rights come from `01-interfaces.md` §3.2.

| Service | Networks | Route out | Secrets mounted | DB role |
|---|---|---|---|---|
| `edge` | ingress, internal | none on Linux; yes on Docker Desktop | none | none |
| `web` | internal | none | db_web, service_auth_web, service_auth_release, token_pepper, session_secret, totp_encryption_key | rubrica_web |
| `grading-agent` | internal, llm-egress | provider host via llm-proxy only | db_grading, service_auth_web, service_auth_grading_agent, llm_api_key | rubrica_grading |
| `chat-agent` | internal, llm-egress | provider host via llm-proxy only | service_auth_web, llm_api_key | none |
| `instructor-agent` | internal, llm-egress | provider host via llm-proxy only | service_auth_web, llm_api_key | none |
| `fetcher` | internal, web-egress | public web via web-proxy (non-public ranges denied) | db_fetch, service_auth_grading_agent | rubrica_fetch |
| `ingestion` | internal | none | db_ingest | rubrica_ingest |
| `parser` | none (`network_mode: none`) | none | none | none |
| `mcp-server` | internal | none | db_mcp, token_pepper | rubrica_mcp |
| `release` | internal | none | db_release, service_auth_release | rubrica_release |
| `db` | internal | none | all db_* passwords (for role setup) | owner |
| `mailpit` | internal | none | none | none |
| `llm-proxy` | llm-egress, public | allow-list: provider host only | none | none |
| `web-proxy` | web-egress, public | public internet, non-public ranges denied | none | none |

All containers run as non-root with a read-only root filesystem, `cap_drop: [ALL]` and `no-new-privileges`. `egress_smoke.sh` checks each of these properties on every CI run.

## 4.6 Advisory drill note

Practice run on an invented torch advisory: [`practice-2026-11-30.md`](../advisory-drill/practice-2026-11-30.md). Finding out that we were affected, and where, took about 2 minutes. Only the `ingestion` image held the package, and it has no internet access and can't read submissions or grades. `TODO(E)`: the note for the course's own advisory.

## 4.7 Models and datasets

Text by D (Maha), from `docs/report/02-03-person-d.md`.

**Embedding model.** `BAAI/bge-small-en-v1.5`, MIT licence, revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`, 384 dimensions. All six files are pinned by SHA-256 in `aibom/models.lock`; the weights are `model.safetensors` (`3c9f3166…`). The model is staged into the image at build time and loaded with no Hub access at runtime. C15 refuses to start on any checksum mismatch or any `.bin`, `.pt`, `.pkl` or `.ckpt` file (T-30, T-36). Changing the revision means re-indexing every chunk. The transformers 5 upgrade (worklog `2026-12-01-D4-transformers-5.md`) was checked by comparing vectors on the synthetic sample.

**Datasets.** Everything is synthetic (`docs/seed-data.md`):
- **Seed generator** `seed/generate.py`: fixed random seed, Faker names under `example.edu`, two courses.
- **Canary set** `seed/canaries/`: 11 files covering 10 threats between T-02 and T-34, harmless markers only.
- **Team-written teaching material** in `seed/materials/`.
- **The BO2 essay sample** in `seed/bo2/`.

At runtime, the untrusted sources are instructor uploads, third-party chapters, blog comments and cited web pages. They are listed in `aibom/aibom.cdx.json` so an advisory about a parser or a source can be traced to what it touches.

**Hosted model.** None in use. There were no provider keys, so a scripted model answers every call.
