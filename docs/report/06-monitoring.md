# §6 Runtime monitoring and incident response (draft)

Owner: E; C writes 6.3 (how agents stop). The brief asks for: what is logged (every tool call, at minimum), what triggers an alert, how the agent is stopped, and a one-page incident runbook. Updated 8 Dec 2026. The audit log, pause, kill switch and four alerts are built. The rest of E11 (the monitor job and alert emails) isn't.

## 6.1 What is logged

One `audit_log` row (D6) for every MCP tool call, every model call and every human decision (approve release, decide appeal, accept key, pause, kill switch). It is written by `backend/common/audit.py`. Columns are in `01-interfaces.md` §8.

- **Free text is redacted.** Any string argument longer than 64 characters is replaced by `{len, sha256}`. That makes the log safe to show and keeps injected text from flowing back out through it.
- **Append-only.** Every database role has `INSERT` only, and a trigger raises on `UPDATE` or `DELETE` (D1).
- **Tamper-evident.** `hash = SHA-256(prev_hash ‖ canonical JSON)`. `scripts/verify_audit_chain.py` reports the first broken row; operators run it by hand, and the T-32 test runs it. The instructor's audit view also checks the chain each time it opens, with a database function.
- `orchestrator_transcripts` keeps the planner's full context at every step. By design it contains no student text, which the T-04 test checks for the canary.

Rows from a grading run in the running stack on 8 Dec (scripted model), oldest first:

| Actor | Action | Decision | Summary |
|---|---|---|---|
| grading-agent | `tool:store_proposed_grade` | allowed | proposed grade ID |
| grading-agent | `model_call` | allowed | role=orchestrator, 435 input tokens |
| grading-agent | `grading_run_end` | allowed | steps=4, stored=1, queued=0 |
| grading-agent | `revoke_tokens` | allowed | revoked=1 |
| instructor | `approve_release` | allowed | after=released, total=3 |
| instructor | `notify_release` | allowed | grade ID |

## 6.2 Alerts

The database writes the built alerts in the same transaction as the event, and the instructor's audit view shows them. No email is sent. The other rules were planned for a monitor job that isn't built, so those events are only in the audit log.

| Rule | Fires when | Threat | Built |
|---|---|---|---|
| Denial spike | one agent gets more than N `E_SCOPE`, `E_AUTH` or `E_INVALID_ARGS` in 5 minutes | T-02, T-05 | no |
| Answer-key overlap | any `answer_key_overlap` row | T-01 | yes |
| Validator rejections | more than N% of a run's attempts rejected | T-04 | no |
| Full-marks rate | more than N% of a run flagged `full_marks` | T-04, T-09 | no |
| Fetcher blocked | any `non_public_address` block | T-08 | no |
| Budget | 80% and 100% of a course's daily budget | T-25 | yes (two alerts) |
| Tool-list mismatch | an agent refused to start on the MCP hash check | T-18 | yes |
| Chain broken | `verify_audit_chain.py` fails | log tampering | no (the audit view shows it) |
| Pause or kill switch | any change | operator awareness | no |

## 6.3 Stopping an agent

An instructor can pause one course (with re-authentication), and an operator can stop every course with `scripts/kill_switch.py`. During a grading run, either one does the following:

1. The flag is set and an audit row is written (`pause` or `kill_switch_on`).
2. The agents' tokens are revoked, so the MCP server answers `E_AUTH` to their next call.
3. A model call already in progress finishes. The model adapter refuses the next one (`E_PAUSED`, audited as denied).
4. The grading harness, not the model, moves every ungraded submission to the manual queue with the reason `paused`, and ends the run. Instructors grade those by hand, even after a resume.

The chat and instructor agents stop the same way, and a reply that was in progress is not shown. Students can still submit work. A quick resume doesn't revive stopped work, because its token stays revoked. The web app's database role can't change the kill switch, so a compromised web app can't turn it off.

**Limit:** the checks run inside the agents' own code. Code that took over an agent container could ignore them and keep calling the model provider with that container's key, though the MCP server would still refuse it. For that case the runbook also stops the containers.

Evidence: `tests/authz/test_e10_pause.py` stops grading runs and chat replies part-way through. In the running stack with the scripted model, a run of 3 submissions ended 2.6 seconds after the pause with all 3 in the manual queue.

## 6.4 Infrastructure containment already in place

Even with no alert firing, a misbehaving agent is boxed in by the deployment (see §4.5):
- agents can reach only the provider host, through `llm-proxy`;
- the fetcher can't reach internal ranges;
- the parser has no network and no secrets;
- every service has its own database role and secrets.

`scripts/egress_smoke.sh` proves this on every CI run.

## 6.5 Runbook

[`docs/runbook.md`](../runbook.md), one page: detect, triage, contain, recover, communicate, after the incident.

**Timed run, 9 Dec.** A fresh copy of the stack with demo data and the scripted model. Claude Code ran the commands at E's request, with the kill switch used in the middle of a live 12-submission grading run. Times are from the start of that run.

| Time | Step | Result |
|---|---|---|
| 1.1 s | Detect | simulated: someone reports a misbehaving grader |
| 1.6 s | Triage | audit view and audit query answered |
| 3.1 s | Contain: kill switch on | 1 agent token revoked |
| 5.5 s | The run stops | next model call refused (`E_PAUSED`); all 12 submissions in the manual queue, no grades stored |
| 6.6 s | Try a new run | all 7 waiting submissions went to the manual queue instead of the AI |
| 7.7 s | Stop the agent containers | the web app stayed up |
| 7.8 s | Check the audit chain | intact |
| 22.8 s | Restart the containers | all healthy; the kill switch was still on |
| 25.4 s | Kill switch off | agents allowed again |
| 33.5 s | New grading run | 3 of 3 submissions processed |

These are machine times. A person also has to notice, decide and type, so the runbook's 10 minutes for triage isn't tested. Pausing one course, rotating keys and sending messages weren't part of this run.

The run found two mistakes in the runbook, both fixed: the audit query sorted by a random ID, so it didn't show the newest rows; and the audit-chain script can't reach the database from a laptop.
