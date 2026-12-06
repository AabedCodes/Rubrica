# E10: course pause and kill switch

- **Author:** C (@NourElghaly)
- **Date finished:** 2026-12-06
- **PR / commits:** branch `C/E10-kill-switch`, stacked on the grading worker (#67)
- **Threats / controls:** C28, C29, C30, C31
- **Feeds report sections:** §2, §3, §6, §8
- **AI assistance:** Claude Code (Claude Opus 5.5) wrote the code, tests, docs and this entry from a plan a teammate approved in the session

## What was done

- Routes to read, pause and resume a course's agents (`backend/app/routes/controls.py`).
- `scripts/kill_switch.py on|off|status` for operators.
- Submissions left over when a grading run stops now reach the manual queue. Before, a real pause left them in neither place.
- The chat and instructor agents stop mid-reply. Before, they could keep calling the model.
- The web app's database role can no longer change the kill switch (migration 0016).

## How

The flags in `course_controls` stop the agents, and revoking the tokens stops work already under way. The grading agent reads the flags and its token from the database before each model call (`RunGuards`). The chat and instructor agents have no database access, so `TokenControls` asks the MCP server whether the token still works. The web app checks the flags again before showing a reply.

The kill switch runs in the `migrate` container, like `make totp`, because only the owner role can change the global row.

For E11: the audit actions to alert on are `pause`, `resume`, `kill_switch_on` and `kill_switch_off`.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| The harness queues leftovers through a database function | keep using the MCP tool | the MCP server refuses the token once the course is paused |
| A crashed run queues nothing | queue as `grader_error` | a new run can grade what is left |
| A revoked run token counts as paused | check only the flags | a pause followed by a quick resume would otherwise let the old run continue |
| Withhold a reply that was in progress | show it | the agent may have been paused because its replies are bad |
| Students see only that agents are paused | show the reason | it may describe an incident |
| While the kill switch is on, instructors see a fixed reason | the operators' reason | it may name other courses |
| Remove the web role's right to change the kill switch | leave 0007 as it was | a compromised web app could have turned it off |

## Deviations from the plan or `01-interfaces.md`

- `01-interfaces.md` changed in this PR: §3.1, §3.2, §6 and §10.2.
- The E14 plan and the runbook said to re-run grading after an incident. Submissions already in the manual queue are graded by hand instead; sending them back to the AI would need a new route. The runbook now says so.

## Evidence

- `tests/authz/test_e10_pause.py`: re-auth, who can pause, what students see, and the web role's missing right. Pause, pause then resume, and kill switch each stop a grading run at its first and fourth model call; no further call starts and every submission ends graded or queued. Pause and kill switch during a chat or instructor-agent reply: no further model call, and the reply is withheld.
- Running stack, scripted model: pausing took 0.03 s, and the run ended 2.6 s later with all 3 submissions in the manual queue. The kill switch took 2.5 s; chat was refused while it was on and worked again after `off`. The kill switch was not tried during a live run, only in the tests. Test data was removed afterwards.

## Open items

- **Alerts (E11):** none yet when a pause or the kill switch changes.
- **Manual queue (D):** its routes aren't built, so queued submissions can't be graded in the app yet.
- **Residual risk:** the checks run in the agents' own code, so a compromised agent container could ignore them and keep calling the model provider. The MCP server would still refuse it. The runbook stops the containers in that case.
- **Residual risk:** agents need the MCP server before each model call, so if it is down, chat fails.
