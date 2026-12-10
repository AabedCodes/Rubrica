# E14: timed runbook run, supply-chain rows and report gaps

- **Author:** E (@AabedCodes)
- **Date finished:** 2026-12-09
- **PR / commits:** #79
- **Threats / controls:** T-16, T-17, T-32, C14, C16, C30
- **Feeds report sections:** §4, §5, §6, §7, §9
- **AI assistance:** Claude Code (Claude Opus 5.5) ran the drill, looked up the package details and wrote the text. E's lesson in §9 is E's own point; the assistant tidied the wording and added the torch example.

## What was done

- Ran the incident runbook on a fresh copy of the stack and timed it (§6.5).
- Fixed two runbook commands that didn't work.
- Filled in SC-52 to SC-62 and wrote §5.3, the AI-use summary and E's part of §9.
- Turned on private vulnerability reporting in GitHub.

## How

The drill used its own Compose project name, so it had a separate database. All of it was deleted afterwards. Package details come from PyPI, npm, the image registries and GitHub, checked on 9 Dec.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Use the kill switch during a live run | Pause one course | E10 had only tried the pause on a live run |
| "By hand" as the update path for SC-52 to SC-62 | Dependabot, as in the older rows | The repository has no Dependabot configuration |
| Say that `CODEOWNERS` isn't enforced | Leave "required reviewer" | GitHub's code-owner review setting is off |

## Deviations from the plan or `01-interfaces.md`

None.

## Evidence

The timing table in `docs/report/06-monitoring.md` §6.5.

## Open items

- Older inventory rows still name Dependabot and pip-audit, which aren't set up.
- Not timed: pausing one course, rotating keys, messages, and people's reaction time.
- The note for the course's own advisory (§4.6).
- The disclosure statement's response time, which the team must choose.
- D's row in the AI tool table.
