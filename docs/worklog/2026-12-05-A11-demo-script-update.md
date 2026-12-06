# A11: demo script, second draft (live or mock per step)

- **Author:** A (@JoudyElGayar)
- **Date finished:** 2026-12-05 (second draft; rehearsals and the backup recording still to come)
- **PR / commits:** PR not opened yet; branch `A/A11-demo-script` (rebuilt from `main` at `436885e`)
- **Threats / controls:** T-02, T-04, T-05, T-37 (the demo's control steps); C14 (step 8)
- **Feeds report sections:** demo (brief §5), §8 (residual risk, step 9)
- **AI assistance:** Claude Code (desktop app, Claude Opus 5.5) checked the 27 Nov draft against `main` and the open PRs, rewrote the status-dependent parts and wrote this entry, under A's direction. A checks the script against the slide deck before it's pushed.

## What was done

- **The 27 Nov draft** (`docs/demo-script.md`, first worklog `2026-11-27-A11-demo-script-draft.md`) is brought onto today's `main`. The branch was rebuilt so it no longer edits `docs/worklog/README.md`, which the team stopped using on 30 Nov (#35).
- **New "Today (5 Dec)" column:** for every step, whether it can run live, only on mock data, or not yet, and which task or PR it waits on.
- **Mock mode:** the commands to run it, and the line to say when a step uses mock data.
- **Step 8** now uses a real, finished finding: the cross-spawn critical advisory (remediation log row 11), with the Mailpit image as an alternative. It replaces the minimatch candidate, which isn't fixed.
- **Step 9** carries the A4 grader caveat and a fallback if A9's figure doesn't exist.
- **Checklist:** the TODOs are replaced with real commands (the chain verifier from #49, the port variables), and the canary values are checked: the seed has `CANARY-T04-772d`, `CANARY-T02-062e` and `CANARY-T09-0c97`; the mock data has `CANARY-T04-7f3a` for T-04.
- **Two Q&A rows added:** how we know the audit log wasn't edited, and how much of the demo is mock data.

## How

Every "Today" entry was checked against `main` at `436885e` and the open PRs (#44–#54). The canaries were read from `seed/canaries/*.json` and `frontend/src/mocks/`, the mock-mode command from `frontend/package.json` (`dev:mock`), and the ports from `deploy/docker-compose.yml`.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Plan for a mostly mock demo now, and decide live or mock per step on Mon 7 Dec | Assume the routes land in time | On 5 Dec none of the agents or routes are merged; a demo that depends on them could fail on the day |
| Say on stage which steps use mock data | Present mock screens without comment | Honest, and the examiners would ask anyway (new Q&A row) |
| Step 8: cross-spawn | Mailpit image (row 12); minimatch (not fixed) | It's finished, it's A's own fix, and it has a clean before and after (`npm audit` failing, then passing) |
| Rebuild the branch from `main` without the README edit | Push the old commit and fix it in a second commit | It was never pushed; one clean commit is easier to review. The old local commit is kept as `A/A11-demo-script-old-draft` until this merges |

## Deviations from the plan or `01-interfaces.md`

- The plan expects a live demo. Most steps can't run live on 5 Dec (see the "Today" column); this is recorded and decided on 7 Dec.
- `01-interfaces.md`: no change.

## Evidence

- `make lint` passes; `make test`: Vitest 113 passed; pytest 124 passed, 61 skipped (documentation only). Both files scanned for invisible characters: clean.
- Canary values checked in `seed/canaries/` and `frontend/src/mocks/`.

## Open items

- **A:** check the script against the slide deck; fill in presenters with the team; record the backup video on Mon 7 Dec and add its timestamps; two rehearsals on Tue 8 Dec.
- **Mon 7 Dec:** update the "Today" column from `main` and choose live or mock per step.
- **E:** confirm step 8 (who presents it, which scan output is shown).
- **B:** the control demos in steps 4–6, once C4–C7 exist; otherwise present them on mock data.
- Delete the local branch `A/A11-demo-script-old-draft` after this merges.
