# Handover: Aabed's remaining tasks go to Omar and Nour (30 Nov 2026)

Aabed (E, and B since 28 Nov) is handing the rest of his task list to **Omar** and **Nour**. Each of you has a GitHub issue with the same checklist; tick items there and write a mini report per finished task (`docs/worklog/`, see `CLAUDE.md`).

**Aabed keeps:** repository admin (merges, branch protection, required checks; that can't move to another account) and the A4 blind grading sheet. Ask him for merges and settings.

**Start here:** `docs/teammate-onboarding-prompt.md` (paste it into your coding assistant with your letter), then this file, then the plan file named in each task.

## Who gets what

| Task | Plan reference | New owner | Status | Blocked by |
|---|---|---|---|---|
| B3 route authorization matrix | `docs/plan/B-security-architect.md` §B3 | **Omar** | not started | the FastAPI app (E4 below) |
| B5 token-scope suite | B §B5 | **Omar** | not started | E5 (below) and C2 (Nour) |
| B6 T-14, T-27, T-32 tests | B §B6 | **Omar** | not started | D6 (Maha), web app, E6 |
| B7 threat-model revision + revised DFDs | B §B7 | **Omar** | started: `docs/threat-model/changes.md` | none: draft due **Wed 2 Dec** |
| B9 traceability matrix | B §B9 | **Omar** | not started | B8 results (CI artifact) |
| B10 report assembly (editor) | B §B10 | **Omar** | not started | sections |
| B11 control-demo rehearsal | B §B11 | **Omar** | not started | A, C |
| E4 identity: login, TOTP, sessions, CSRF, re-auth, security headers + **FastAPI app skeleton** | `docs/plan/E-platform-devsecops-engineer.md` §E4 | **Omar** | not started | **issue #29 (Maha): grants on `sessions`** |
| E5 capability tokens | E §E5 | **Omar** | not started | **issue #29 (Maha): grants on `capability_tokens`** |
| E6 audit library + `verify_audit_chain.py` | E §E6, E11 | **Omar** | not started | **issue #29 (Maha): hash-chain trigger** |
| T-28 account takeover test | E §E13 | **Omar** | not started | E4 |
| Report §4, §5, §6 (finish the drafts) | E §E14 | **Omar** | drafts in `docs/report/04-06`, data in `docs/remediation-log.md`, `docs/worklog/2026-11-29-*` | none |
| E15 clean-machine README run | E §E15 | **Omar** (with Nour) | not started | everything, **Tue 8 Dec** |
| E16 real advisory drill | E §E16 | **Omar** | practice done: `docs/advisory-drill/practice-2026-11-30.md` | the instructors' advisory (Week 13) |
| E9 limits and budget caps | E §E9 | **Nour** | not started | E4 (Omar) and your own C1 adapter |
| E10 kill switch + course pause | E §E10 | **Nour** | not started | your C3 harness, issue #29 (`course_controls`), A's button (done in A7) |
| E11 alert rules + monitor job | E §E11 | **Nour** | not started | E6 (Omar), issue #29 (`alerts`) |
| T-25 chat flood, T-26 upload flood tests | E §E13 | **Nour** | not started | E9 |
| T-15 parser isolation, T-30 model file tests | E §E13 | **Nour** | not started | PRs #27 and #34 merged |
| Bump the test database to pgvector 0.8.7 (`Makefile` `TESTDB_IMAGE`, CI `db-tests` service) and make `db-tests` + the E8 jobs required checks | worklog `2026-11-29-E8-sbom-and-gates.md` | Nour (code), Aabed (settings) | not started | PRs #27, #34 merged |

Nour's own C tasks (C1 to C12) come first: nothing AI exists yet, and the walking skeleton was due 27 Nov. The E9 to E11 items were picked for Nour because they plug into the C1 adapter and C3 harness he is writing anyway.

## What already exists (don't rebuild it)

- **Platform:** Compose stack with isolated networks and egress proxies (`deploy/`), edge proxy, `scripts/egress_smoke.sh`.
- **CI** (`.github/workflows/ci.yml`): lint, test, pins, frontend, compose-smoke, worklog. In open PRs: `db-tests`, secrets, deps, models, admission and images-sbom.
- **Verification framework** (PR #27): `@verification` decorator, `rubrica_db` fixture, `make verify`, the report generator, `scripts/check_coverage.py`, and the test guide in `tests/verification/README.md`. **Read the guide before writing any test.**
- **Supply chain** (PRs #33, #34): `make scan`, `make sbom`, `make affected NAME=... SPEC=...`, `security/accepted-findings.toml` (acceptances expire **9 Dec**), `docs/remediation-log.md`.
- **Docs:** runbook, AI-assisted development policy, report drafts §4–§6, threat-model change log, drill practice.
- **Findings handed to Maha:** issue #26 (RLS enrollment gap) and issue #29 (grants and the audit trigger).

## Open PRs waiting for review (anyone but the author)

- **#27:** B1, B2, B4, B8. Needs Joudy's re-approval.
- **#33:** mistune fix (Maha's dependency).
- **#34:** E8 SBOM and gates, stacked on #33.
- **#35:** remove the worklog index.

## Key dates

Wed 2 Dec: B7 draft, drill practice done. **Fri 4 Dec: feature freeze; `check_coverage` starts failing CI for every Critical/High threat without a passing test.** Mon 7 Dec: report sections. Tue 8 Dec: assembly and clean-machine run. Wed 9 Dec: submission; the scan acceptances expire.
