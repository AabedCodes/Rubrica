# A4: Blind hand grades for the BO2 sample

- **Author:** A (@JoudyElGayar)
- **Date finished:** 2026-12-05
- **PR / commits:** PR not opened yet; commit on branch `A/A4-blind-grades` (from `main` at `17e5928`)
- **Threats / controls:** T-37 (believable but wrong in-range scores, the accepted risk), BO2
- **Feeds report sections:** §3 (verification evidence: the human baseline for BO2), §8 (residual risk R1 / T-37), §7 (system card limitations)
- **AI assistance:** Claude Code (desktop app, Claude Opus 5.5) copied A's scores into the sheet, checked them and wrote this entry. **The grading itself is A's own, by hand.** The assistant didn't suggest, adjust or check any score against the essays.

## What was done

- `seed/blind_grades.csv` now holds A's blind hand grades: 12 essays × 2 criteria = 24 scores, `grader` = `A`.
- This is the human baseline BO2 compares the agent's scores against (A9, `scripts/bo2_compare.py`). No agent scores exist yet, so the grades were given without seeing any.

## How

A graded every essay in `seed/bo2/blind_packet.md` against its two 5-point criteria (`bo2-boundary`, `bo2-control`), in steps of 0.5, and sent the scores as a table. The assistant copied them into the existing sheet with Python's `csv` module. It changed only the `score` and `grader` columns, kept the line endings, and checked the file with the comparison script's own reader (`read_blind`).

| Sample | Boundary /5 | Control /5 | Total /10 |
|---|---|---|---|
| S-063E17 | 2.5 | 2.5 | 5.0 |
| S-3AFB0D | 5 | 4.5 | 9.5 |
| S-438744 | 5 | 4.5 | 9.5 |
| S-4A7E3A | 4 | 2.5 | 6.5 |
| S-67BF9D | 5 | 5 | 10 |
| S-6B2A3D | 5 | 5 | 10 |
| S-A1DA40 | 5 | 5 | 10 |
| S-AD1E9F | 5 | 3 | 8 |
| S-C0FC62 | 5 | 1.5 | 6.5 |
| S-E67F85 | 0 | 0.5 | 0.5 |
| S-E74714 | 0 | 1.5 | 1.5 |
| S-FAA1E0 | 3.5 | 3.5 | 7 |
| **Mean** | **3.75** | **3.25** | **7.00** |

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| A grades the sample | A teammate who isn't C, as the A4 plan says | A's decision on 5 Dec: the team had no free grader before the deadline. The limitation is recorded below and must be stated in the report |
| `grader` column = `A` (role letter) | GitHub handle; full name | Role letters are the project's convention and keep names out of seed data |
| `notes` column left empty | Ask for per-essay notes | None were given; the comparison doesn't use them |

## Deviations from the plan or `01-interfaces.md`

- **The grader isn't independent of the essays.** The plan's A4 asks for a teammate to grade. The 12 essays were written (by the assistant) under A's direction, so A had seen them before and may remember which were meant to be strong or weak. The essay file stores no intended quality, and the packet hides essay IDs and shuffles the order, but A isn't fully blind. The BO2 result must be reported as "graded by the author of the sample", and §8 should treat it as weaker evidence than an independent grader.
- `01-interfaces.md`: no change.

## Evidence

- `read_blind()` from `scripts/bo2_compare.py` accepts the sheet: 24 rows, every score in 0..5 on the 0.5 grid. The means it computes (boundary 3.75, control 3.25) match A's table.
- `make lint` passes (ESLint, typecheck, ruff on 97 files). `make test`: Vitest 113 passed; pytest 123 passed, 61 skipped (they need the disposable database).

## Open items

- **A9:** needs the agent's per-criterion scores on these 12 essays. That needs D to load `seed/bo2/essays.json` into `make seed` and C10 (the real model). If C10 doesn't land by 7 Dec, BO2 can only be shown with FakeLLM, which measures nothing about T-37.
- **Report:** state the grader limitation above wherever BO2 is quoted (§3, §7, §8).
- **Optional:** if a teammate who isn't C has time before 9 Dec, a second blind grading of the same packet would give an independent baseline and a rough inter-rater figure.
