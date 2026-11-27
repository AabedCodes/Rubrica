# A10: Report §7–§9 drafts (governance, residual risk, lessons)

- **Author:** A (@JoudyElGayar)
- **Date finished:** 2026-11-28 (first drafts; final versions due Mon 7 Dec)
- **PR / commits:** no PR yet, at A's request. Branch `A/A10-governance-drafts`, rebased on `main` at `cfaa661`.
- **Threats / controls:** R9, R10, SO7; C25, C28, C36; T-01–T-05, T-37 (residual risk)
- **Feeds report sections:** §7, §8, §9
- **AI assistance:** Claude Code (desktop app, Claude Opus 5.5) drafted the three sections and this entry, under A's direction. Every status was checked against `main` and the open PRs. Facts not in the repository are `TODO(<owner>)`.

## What was done

- **`docs/report/07-governance.md`:**
  - **Audit-trail design:** what each row holds and why; who writes, reads and checks it; and a seven-step walk from a released grade back to its inputs, approver and integrity check (SO7).
  - **Status line:** the table and grants are **built**, the writers, verifier and alerts are **planned**, and the audit view is **on mocks**.
  - **Pointers:** to the system card and the disclosure statement, both in #19.
- **`docs/report/08-residual-risk.md`:** nine risks.
  - The plan's risks: T-37 (R1), the in-range part of T-04, a paraphrased key, approving without reading, a poisoned approved source, provider retention.
  - Two found while building: R7, text that extraction drops (A5); and R8, an admission-check gap for transitive dependencies (A1/A10 minimatch item).
  - Each control is marked built, in review, on mocks or planned.
- **`docs/report/09-lessons-contribution.md`:** A's five lines with the status of each piece, candidate lessons, slots for B–E, and a contribution table to regenerate from git.

## How

Rebased the earlier local draft branch onto `main`. **Removed its `docs/system-card.md`:** the system card and disclosure statement are A10's PR #19, which marks statuses from `main` and would otherwise conflict. Then rewrote §7–§9 so nothing describes a planned control as working.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Four statuses (built, in review, on mocks, planned) | Built or planned only | Much of A's front end is committed but sits on mocks; calling it built would overstate it, and calling it planned would understate it |
| The system card is dropped from this branch | Keep two copies | #19 is the reviewed version; one source of truth |
| Two new residual risks (R7, R8) | Only the plan's list | Both came out of real work and belong in §8 with their evidence |
| No PR | Open one now | A asked; these drafts change as owners fill their `TODO`s |

## Deviations from the plan or `01-interfaces.md`

None. §8 R8 and §9 record the §3.2 reporting-role gap and the transitive-dependency gap as findings; they are not changes.

## Evidence

- All statuses checked on 2026-11-28 against:
  - `main` at `cfaa661` (file tree, migrations, compose file);
  - open PRs #8, #17, #18, #19 and #20;
  - local branches A6, A7, A8 and A9.
- Files scanned for invisible characters: clean.

## Open items

- **Owner inputs:**
  - C: provider, R7 retention, referral sentence.
  - E: verifier schedule, alert thresholds.
  - B: verification figures.
  - Repo admin: private vulnerability reporting.
  - Team: lessons and response times.
- **Statuses:** update as PRs merge; regenerate the contribution log from git before submission.
- **PR:** open one for these drafts when A says so.
