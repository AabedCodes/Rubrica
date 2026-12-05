# A10: audit-trail write-up, status refresh and contribution log

- **Author:** A (@JoudyElGayar)
- **Date finished:** 2026-12-05
- **PR / commits:** PR not opened yet; commit on branch `A/A10-audit-trail` (from `main` at `436885e`)
- **Threats / controls:** R9 (audit log), SO7 (traceability), C11, C31; T-32 (chain tampering), T-37 (BO2 caveat)
- **Feeds report sections:** §7 (governance: audit-trail design), §8 (residual risk R1), §9 (contribution log), system card §2 and §7
- **AI assistance:** Claude Code (desktop app, Claude Opus 5.5) read the migrations and open PRs, wrote the new §7.2 text, refreshed the statuses, generated the contribution log from GitHub and wrote this entry, under A's direction. A's own lesson in §9.1 is left for A to write.

## What was done

- **§7.2 audit-trail design** now describes what's really built, instead of the 27 Nov plan:
  - the hash chain computed by D's database trigger (migration 0008), with the exact formula, the head lock, strictly increasing timestamps and the genesis value;
  - the append-only trigger;
  - who can write (every runtime role, insert only), who can read (only `rubrica_web`, limited by row-level security to the course's instructors) and who checks;
  - the Python verifier in #49 and the tamper cases its tests cover.
- **Statuses refreshed** in the system card and §7–§9: A5, A6 and A7 merged, SBOM built (E8), the audit chain built; C1, C2, E5 and E6 in review.
- **§9.3 contribution log** generated from GitHub (44 PRs: authored, reviewed, worklog entries per member) instead of left as `TODO`.
- **A4 caveat** added wherever BO2 is quoted (system card §6, §8 R1): A graded and also directed the essays, so the baseline isn't fully independent.

## How

Every claim was checked against `main` at `436885e` or an open PR:
- **migrations:** 0002 for grants, 0003 for the append-only trigger and the `web` read policy, 0008 for the chain;
- **audit writers:** `grep` for the code that writes audit rows;
- **PR data:** `gh pr list --state all` for the PR data;
- **worklog entries:** `git ls-files docs/worklog` for the entries.

Statuses use the documents' existing scale (built, in review, on mocks, planned).

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Describe the chain from D's merged migration and E6's PR, marking E6 "in review" | Wait for #49 to merge | The design is fixed by the trigger already on `main`; the report only needs the status updated when #49 lands |
| State that `rubrica_web` *can* read `audit_log` (instructor-scoped) | Repeat #49's "runtime roles can't read it" | Migration 0002 grants `SELECT` to `rubrica_web` and 0003 limits it with row-level security; the other runtime roles are insert-only |
| Generate the contribution log from GitHub now | Leave it all `TODO` until the end | The plan says "never from memory"; the table says when it was generated and must be regenerated before submission |
| Credit #48 and #51 to C | Credit them to the account that opened them (B) | Their commits are C's; the PRs were opened from B's account on the shared B/C machine (#47 worklog) |
| Leave owners' facts as `TODO(<owner>)` | Fill them from the plan | The documents' own rule: facts come from owners, figures only from scripts |

## Deviations from the plan or `01-interfaces.md`

- **§8's hash formula:** `01-interfaces.md` §8 on `main` still says "canonical JSON of the row". §7.2 uses the formula the trigger actually computes, which #49 proposes for §8. If #49 changes before merging, §7.2 follows it.
- `01-interfaces.md` isn't changed here.

## Evidence

- `make lint` passes; `make test`: Vitest 113 passed; pytest 124 passed, 61 skipped (they need the disposable database).
- The edited documents were scanned for invisible characters: none.
- **`TODO`s left, by owner:** B 8, C 8, E 6, D 3, A 3 (A's lesson, the §7.1 summary, regenerating §9.3), A9 3, team 3, repo admin 2. Some `TODO`s name two owners, so they count for both.

## Open items

- **A:** write your own lesson in §9.1; add the §7.1 summary once the owners' `TODO`s are filled; regenerate §9.3 before submission.
- **Everyone:** five lines and one lesson in §9.1, and the "report sections drafted" column.
- **E:** where the chain verifier runs (§7.2); alert thresholds and runbook (system card §8); the AI-assistance summary (§9.3).
- **C, E:** walk the disputed-grade trace once on demo data (§7.2), after C5, D3 and E11.
- **Repo admin and team:** enable private vulnerability reporting; agree the acknowledgement time (disclosure statement).
- **When #49, #50, #51 or #48 merge:** change their "in review" to "built".
