# D11: Report rows for §2, §3 and §4, and Q&A answers

- **Author:** D (@mahashakshuki)
- **Date finished:** 2026-12-06
- **PR / commits:** #58 (second commit on `d/D3-grade-release`)
- **Threats / controls:** C03, C04, C05, C06, C07, C08, C09, C10, C15, C24, C31; T-03, T-06, T-08, T-09, T-11, T-13, T-14, T-20, T-24, T-29, T-33, T-34, T-36
- **Feeds report sections:** §2, §3, §4 (models and datasets), presentation Q&A
- **AI assistance:** Claude (Claude Opus 5.5, claude.ai agent session) drafted both files from the code and the earlier D worklogs. D checks them before B assembles the report.

## What was done

- `docs/report/02-03-person-d.md`: D's control rows for §2 (file and function for each control, and the change from M1), D's test rows for §3, and the models-and-datasets text for E's §4.
- `docs/report/person-d-qa.md`: answers to the four questions the D plan says to prepare, plus likely follow-ups.

## How

Each row was written by reading the named function, not from the plan, so the report describes what was built. Where the build differs from the plan, the row says so. The main case: plain `http://` citations are refused today because the proxy only tunnels port 443.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| One file with D's rows for B to paste | Edit B's §2 and §3 files directly | Those files don't exist yet and B is the editor |
| Mark live-model figures `TODO (D11)` | Leave the column out | §3 must show the probabilistic part is planned; the numbers wait for API keys |
| Q&A answers name the test that proves each claim | Prose only | Examiners may ask "how do you know"; the test name is the answer |

## Deviations from the plan or `01-interfaces.md`

None in this entry. The rows record the existing `proxy_transport_policy` restriction: plain `http://` is refused, where the plan allows ports 80 and 443.

## Evidence

Documentation only. Every file and function named in the rows was checked to exist on `d/D3-grade-release`.

## Open items

- D11 live runs for T-03 and T-20 (needs the provider keys and C's agents).
- §3 route-level evidence for T-14, T-29, T-34 and grade release (needs E4).
- B: take the rows into §2 and §3 and take the counts from `report.md`.
