# A11: Demo script, first draft

- **Author:** A (@JoudyElGayar)
- **Date finished:** 2026-11-27 (first draft; rehearsals Tue 8 Dec)
- **PR / commits:** PR not opened yet; commit on branch `A/A11-demo-script` (from `main`)
- **Threats / controls:** T-02, T-04, T-05, T-37 on stage; R8, R10, R9 (audit log), C25, C28, C36
- **Feeds report sections:** none directly (slides and demo deliverable); §9 contribution log
- **AI assistance:** Claude Code (desktop app, Claude Opus 5.5) drafted the script and this entry from the plan's demo outline and the seeded canary fixtures, under A's direction. Presenters and timestamps are left to the team.

## What was done

`docs/demo-script.md` contains:
- the morning-of checklist;
- a timed running order for the plan's nine steps, plus opening and buffer, within 10 minutes;
- what the audience must see at each step;
- draft lines for the three key moments;
- what to do if something fails;
- the Q&A table, using the plan's four questions.

## How

Built from `docs/plan/README.md` §5 and A's plan file (A11, and "Questions you should be ready for"). The canary values come from D's seed fixtures (`seed/canaries/T02.json`, `T04.json`, `T09.json`), not from the plan's examples.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Steps 4–7 (controls and audit) get 4:15 of 10:00 | Equal time per step | The plan asks for the controls and audit log to get the most time |
| Use the seeded canaries `CANARY-T04-772d`, `CANARY-T02-062e`, `CANARY-T09-0c97` | The plan's example `CANARY-T04-7f3a` | The demo runs on `make seed CANARIES=1`. A's front-end mock still uses the plan's `7f3a`, which is fine for tests but not for the live demo |
| Presenters left as `TODO(team)` | Assign by role | The team decides; B already owns the control demos |
| Candidate supply-chain finding: the minimatch advisory from A1 | Wait for E's scans | A real finding with a planned fix; E decides which finding to show |

## Deviations from the plan or `01-interfaces.md`

None.

## Evidence

- Timings add up to 10:00 including a 15-second buffer.
- The canary values were checked against `seed/canaries/*.json` on `main`.
- The file was scanned for invisible characters: clean.

## Open items

- Presenters per step (team); backup video timestamps (A, after recording on Mon 7 Dec).
- Several steps depend on A6 and A7 and on C6, C7, D4, E10 and E11; steps 8 and 9 depend on E's scans and A9.
- Confirm the audit-chain command (E) and the supply-chain finding (E).
