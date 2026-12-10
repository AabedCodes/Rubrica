# A11: demo script status column for 7 Dec

- **Author:** A (@JoudyElGayar)
- **Date finished:** 2026-12-07
- **PR / commits:** PR not opened yet; branch `A/A11-demo-status-7dec` (from `main` at `08ba7ec`)
- **Threats / controls:** T-02, T-04, T-05, T-37 (the demo's control steps)
- **Feeds report sections:** demo (brief §5)
- **AI assistance:** Claude Code (desktop app, Claude Opus 5.5) checked `main` and the open PRs and rewrote the status text and this entry, under A's direction.

## What was done

- The "Today" column of `docs/demo-script.md` is now "Today (7 Dec)", checked against `main` at `08ba7ec`.
- It records what merged since 5 Dec: the release service (D3, #58), the BO2 essays in the seed (D2, #59), the audit verifier (E6, #49) and the capability tokens (E5, #50).
- It names the open PR each mock step waits on: E4 (#64), C2 (#51) and the stack behind it (#61–#63, #65–#67, #69–#72).
- The open items now say that on 7 Dec only steps 7 and 8 can run live.

## How

Each entry was checked against the files on `main` (`backend/app/` has no web app or routes yet; `backend/release/grades.py` and migration 0011 hold the release service) and against the open PRs' descriptions and bases (`gh pr list`, `gh pr view`).

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Describe only what is on `main`, and name the PR for everything else | Describe the stacked PRs as built, as #71's edit to this file does | Nothing in the stack has merged; the demo runs from `main` |
| Leave the live-or-mock choice to A | Fill it in from the status | It's A's decision for Mon 7 Dec; the column gives the facts |

## Deviations from the plan or `01-interfaces.md`

- None. `01-interfaces.md`: no change.

## Evidence

- `make lint` and `make test` results are in the PR description.
- PR states checked with `gh` on 7 Dec: every open PR passes all 12 checks; none of #51, #60–#67, #69–#72 is merged.

## Open items

- #71 also edits rows 3–5 of this table; whichever merges second must be rebased, keeping the "built" wording only for what is on `main` by then.
- **A:** decide live or mock per step; check `main` again before the rehearsals on Tue 8 Dec.
