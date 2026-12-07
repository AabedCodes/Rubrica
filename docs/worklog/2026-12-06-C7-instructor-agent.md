# C7: instructor agent, drafts and proposals

- **Author:** C (@NourElghaly)
- **Date finished:** 2026-12-06
- **PR / commits:** branch `C/C7-instructor-agent`, stacked on C6 (#65)
- **Threats / controls:** T-01, T-02, T-35; C05, C11, C12, C21, C22, C25, C28, C29, C30, C31, C33
- **Feeds report sections:** §2, §3, §8
- **AI assistance:** Claude Code (Claude Opus 5.5) wrote the code, prompt, tests and this entry from a plan a teammate approved in the session

## What was done

- Five MCP tools for instructor tokens: `get_assignment`, `list_appeals`, `draft_assignment`, `draft_answer_key`, `propose_grade_change`.
- The `instructor-agent` service (process 4) and the `release` service (process 7) replace their placeholders.
- Routes for the agent, drafts, appeals and grade-change proposals, including the student's appeal form.
- Migration 0014 and the T-02 verification test.

## How

The agent saves drafts and pending proposals through the MCP server. The instructor reviews them on routes that read every number from the database (C25). Deciding a proposal or accepting an answer key goes from the web app to `release`, which checks the instructor's enrolment and re-authentication again.

The chat and instructor agents share `backend/agents/common/turn.py`; their routes share `backend/app/agent_turns.py`. D's routes can call the release service with `internal.release("<action>", member, ...)` in `backend/app/internal.py`. `tests/support/instructor.py` runs the whole path in one process with a scripted model.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| A new secret, `service_auth_release`, held by `web` and `release` only | keep `service_auth_web` | every agent container holds `service_auth_web`, so a compromised agent could have called `release` (C05) |
| `list_appeals` gives no student names or IDs, and the appeal text is wrapped as untrusted | names | not needed to judge an appeal (C12, T-02) |
| One pending proposal per appeal; a database trigger moves the appeal to `proposed` | several | a fooled agent can't flood the instructor |
| Accepting a key draft deletes the old keys of those criteria | keep them as old versions | the grader reads every approved key. The accepted draft stays in `drafts` |
| Only accepting a key needs re-auth; an assignment draft becomes a draft assignment | re-auth for both (plan) | follows §10; publishing needs re-auth anyway |
| An assignment draft is due 14 days after it's accepted unless the request gives a date | a date chosen by the model | `due_at` is required, and the review screen doesn't show one |
| Students appeal by form and by chat | one of them | settles §10.3 question 6; same rule and lock for both |
| 12 steps, 60 seconds, 3,000 output tokens | chat's limits | drafts are longer; starting values |

## Deviations from the plan or `01-interfaces.md`

- Accepting an assignment draft goes through a checked database function in the web app, not through `release`.
- `01-interfaces.md` §2, §3, §5 and §10 updated. Protected files changed for this task: `01-interfaces.md`, `backend/mcp_server/tools.py`, `descriptions.py` (and the C17 snapshot), `prompts/instructor.md`.
- The T-02 seed grade now has `final_scores`; without them no change could be proposed.

## Evidence

- `test_T02_appeal_injection.py` (`CANARY-T02-9d77`): a fooled agent creates a pending proposal only, its release attempt gets `E_SCOPE`, the agents' key gets 401 from `release`, the review shows stored values, and the grade changes from 2 to 4 only after re-auth and accept.
- `tests/authz/test_c7_instructor.py`: proposal rules, access by other users, drafts, key replacement, the appeal form, pause. The agent never sees a transcript (T-35), an answer key or a student's name.
- `tests/unit/test_release_service.py`: every release action needs the key; only `web` and `release` hold it in Compose.
- `make lint` passed; `make test` with the test database: 406 passed, 4 skipped (front-end tests did not run here).
- In the running stack with the fake model and the seeded `CANARY-T02-062e` appeal: the agent proposed 5 of 5; accepting without re-auth got 401 and the grade stayed 2; after re-auth it became 5. From inside `instructor-agent`, `service_auth_release` is absent and its own key gets 401 from `release`.
- The first start failed because the new secret file was missing and Docker made an empty folder in its place. `make up` now stops first and `make secrets` replaces that folder.

## Open items

- **Everyone:** run `make secrets` before the next `make up`; it adds `service_auth_release` and keeps the rest. A database seeded before this PR needs reseeding from empty for the T-02 appeal (its grade has no `final_scores`).
- **D:** routes for approve, publish, upload and the manual queue. No route changes a draft assignment's due date, and none closes an appeal without a proposal.
- **A:** no chat screen for the instructor agent yet.
- **C10:** live runs for T-02. **C9:** tool pinning for this agent.
- **§8 residual:** the agent can't read the submission, so the instructor must check it before accepting. Feedback and rationales are model-written and can mislead. An appeal may contain the student's own name.
