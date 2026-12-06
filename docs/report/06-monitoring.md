# §6 Runtime monitoring and incident response (draft)

Owner: E; C writes 6.3 (how agents stop). The brief asks for: what is logged (every tool call, at minimum), what triggers an alert, how the agent is stopped, and a one-page incident runbook. Status as of 22 Nov 2026: the design is fixed in `01-interfaces.md` §8 and in `docs/plan/E-platform-devsecops-engineer.md` E10/E11; the code lands in E6, E10 and E11.

## 6.1 What is logged

One `audit_log` row (D6) for every MCP tool call, every model call and every human decision (approve release, decide appeal, accept key, pause, kill switch). It is written by `backend/common/audit.py` **[E6]**. Columns are in `01-interfaces.md` §8.

- **Free text is redacted.** Any string argument longer than 64 characters is replaced by `{len, sha256}`. That makes the log safe to show and keeps injected text from flowing back out through it.
- **Append-only.** Every database role has `INSERT` only, and a trigger raises on `UPDATE` or `DELETE` (D1).
- **Tamper-evident.** `hash = SHA-256(prev_hash ‖ canonical JSON)`. `scripts/verify_audit_chain.py` **[E11]** reports the first broken row; it runs nightly and in the T-32 test.
- `orchestrator_transcripts` keeps the planner's full context at every step. By design it contains no student text, which the T-04 test checks for the canary.

TODO: a sample of real rows from the demo run (steps 4 to 6).

## 6.2 Alerts

A `monitor` job runs every minute over new audit rows and writes to `alerts`. It also emails the ops address in Mailpit and shows a banner on the instructor's audit screen. **[E11]** Thresholds are starting values; record the final ones here.

| Rule | Fires when | Threat |
|---|---|---|
| Denial spike | one agent gets more than N `E_SCOPE`, `E_AUTH` or `E_INVALID_ARGS` in 5 minutes | T-02, T-05 |
| Answer-key overlap | any `answer_key_overlap` row | C23 |
| Validator rejections | more than N% of a run's attempts rejected | T-04 |
| Full-marks rate | more than N% of a run flagged `full_marks` | T-04, T-09 |
| Fetcher blocked | any `non_public_address` block | T-08 |
| Budget | 80% and 100% of a course's daily budget | T-25 |
| Tool-list mismatch | an agent refused to start on the MCP hash check | T-18 |
| Chain broken | `verify_audit_chain.py` fails | log tampering |
| Pause or kill switch | any change | operator awareness |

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

[`docs/runbook.md`](../runbook.md), one page: detect, triage, contain, recover, communicate, after the incident. TODO: a timed tabletop run of it once E10 and E11 land, with the timings recorded here.
