# B9, B10: traceability matrix, report §1 to §3 and status updates

- **Author:** B (@omaaryouussef), with updates to A's and E's sections
- **Date finished:** 2026-12-08
- **PR / commits:** branch `B/B9-matrix-and-report`, on top of `B/D6-course-routes`
- **Threats / controls:** all
- **Feeds report sections:** §1 to §8, Appendix A, Appendix D
- **AI assistance:** Claude Code (Claude Opus 5.5) wrote the script, the text, the proposed ratings and this entry. The user asked it to carry out its recommended plan without stopping for approval. Each owner needs to read their section.

## What was done

- `docs/matrix/rubrica-matrix.xlsx`: the matrix (104 rows), the supply-chain inventory (62) and the remediation log (13). `scripts/build_matrix.py` builds it.
- `docs/verification/`: the report from the 8 Dec test run.
- New drafts of report §1, and of §2 and §3.
- §4 to §8, the runbook and the system card now describe what is built.
- 21 rows of `threats.csv` have new evidence. 11 of them have a new M2 rating.
- `test_governance_docs.py`: the check that the system card says "No agent is built yet" is replaced by one for the card's two main limits (scripted model, T-22).

## How

The script joins the M1 matrix and controls, `threats.csv`, the verification results and one residual-risk sentence per threat. Run `make verify`, then `python scripts/build_matrix.py`, to refresh it.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| M1 control and threat pairs without their own test stay in the matrix as "not tested" | leave them out | gaps stay visible |
| T-04 stays Critical | lower it, since fooled grades stay pending | not measured on a real model |
| T-22 stays High and is listed as an open defect | accept it | it can be fixed |
| The spreadsheet is written with the standard library | add openpyxl | no new dependency |

## Deviations from the plan or `01-interfaces.md`

None.

## Evidence

- 45 verification tests: 42 passed, 3 recorded as skipped (two browser tests that passed in CI on 7 Dec, and T-22's expected failure).
- Each of the 30 threats rated Critical or High has at least one row with a passing test.
- Every implementation path in the matrix exists, except C13, which isn't built.
- The spreadsheet's XML is well-formed. It hasn't been opened in Excel.

## Open items

- B: confirm the 11 new ratings, and add the Week 14 isolation patterns to §1.
- E: source, integrity, licence and update path for SC-52 to SC-62; the course's advisory-drill note; a timed runbook run; the torch acceptance that ends on 9 Dec.
- Everyone: your five lines and lesson in §9. A: the contribution log.
- FINDING-C11-01 (T-22) is open.
- No result comes from a real model.
