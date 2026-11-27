# §7 Governance

**Status: draft (A10), checked against `main` at `cfaa661`.** Owner: A. Contributors: C (audit-trail writes), E (audit storage, alerts).

Every mechanism below is marked:
- **built:** on `main`;
- **in review:** an open PR;
- **on mocks:** front end committed, backend not built;
- **planned:** designed, not built.

Facts still to come from owners are `TODO(<owner>)`.

This section covers the system card, the audit-trail design and the disclosure statement.

## 7.1 System card

The system card is `docs/system-card.md` (A10, in review as #19). It marks every component and control as built, in review or planned. `TODO(A)`: a one-paragraph summary here once its owner `TODO`s are filled.

## 7.2 Audit-trail design

**Goal (SO7).** Anyone reviewing a disputed grade can trace it from the released score back to every input and every decision, and can show the record wasn't changed afterwards.

**Status summary:**
- **Built:** the `audit_log` table with every §8 column, including `prev_hash` and `hash`, and insert-only grants for every role (D1).
- **Planned:** the code that writes rows and computes the chain (C's MCP server and harness, the web app's decision routes), the chain verifier (`scripts/verify_audit_chain.py`, E) and the alert rules (E11).
- **On mocks:** the instructor's audit view (A7), which already shows rows, chain status, alerts and before/after values.

### What is recorded (designed in §8; table built)

One row per tool call, per model call and per human decision:

| Field | Holds | Why |
|---|---|---|
| `ts`, `actor_kind`, `actor_id` | when, and who: an agent service name or a user ID | attribution |
| `on_behalf_of`, `course_id` | the user or grading run the token was minted for, and the course | ties agent actions to the human and run they serve |
| `action` | tool name, `model_call`, `approve_release`, `decide_appeal`, `pause`, … | what happened |
| `args_redacted` | arguments with free text replaced by its length and SHA-256; numbers and IDs kept, including score changes as before and after values | compare rows without storing student text or injected content |
| `decision`, `reason_code` | `allowed` or `denied`, with a fixed error code | shows the controls acting (demo step 7) |
| `result_summary` | IDs and counts only | the log can't carry injected instructions |
| `model_id`, `prompt_version` | for model calls and grading results | which model and prompt produced a score |
| `prev_hash`, `hash` | `hash = SHA-256(prev_hash ‖ canonical JSON of the row)` | tamper evidence |

Human-decision rows designed by the front end:
- score changes at approval, with before and after values (A5, in review #17);
- appeal decisions, draft acceptance and rejection, manual grades, pause and resume (A7, on mocks).

The agent's original scores stay in `grading_results`, which is what BO2 compares against.

### Who can write, read and check it

- **Write (built):** every database role has `INSERT` only on `audit_log`; no role has `UPDATE` or `DELETE`, including the owner role at runtime (§3.2, D1). Which code writes which rows is **planned**: C's MCP server and harness write agent rows, and the web app writes human-decision rows.
- **Read (planned; screen on mocks):** instructors, for their own course, through `GET /courses/{id}/audit` (E) and the audit view (A7). Students can't read it. Operators read the table directly during incident response.
- **Check (planned):** `scripts/verify_audit_chain.py` recomputes the chain and reports the first broken row; the audit view shows its result. `TODO(E)`: where the verifier runs (on demand, in the monitor job, or both).

### Tracing a disputed grade (designed; walkable once C5 and D3 write data)

1. **Released grade:** the `proposed_grades` row (`result_ids`, `approved_by`, `approved_at`, `released_at`, `flags`).
2. **Approval:** the instructor's `approve_release` audit row, with any score changes (before and after) and the re-auth that preceded it (C28).
3. **The two grading attempts:** `grading_results` rows (per-criterion scores, `quotes`, `model_id`, `prompt_version`, `validator_status`).
4. **What the grader read:** `submissions.extracted_text`, the same string the review screen showed the instructor (C36). Plus the rubric and key versions in force (`assignments.version`, `answer_keys.version`).
5. **What the orchestrator saw:** `orchestrator_transcripts` for the run. By design it holds no student text, which is what the T-04 test checks.
6. **Every tool call in the run:** `audit_log` rows with `on_behalf_of = run_id`, in order, including denials.
7. **Integrity:** the chain verifies from the first row to the last.

`TODO(C, E)`: run this walk once on the demo data for the report, after C5, D3 and E11 merge.

## 7.3 Disclosure statement

The disclosure statement is `docs/disclosure.md` (A10, in review as #19). It covers:
- where to report: the repository's private vulnerability reporting, which is **not enabled yet** (`TODO(repo admin)`);
- what to include;
- best-effort commitments (acknowledgement time `TODO(team)`);
- what we ask of reporters (synthetic data, canaries only, no testing of other teams).

## 7.4 Feeds and sources

- Controls: C25, C28, C36 (human approval); R9 (audit log); SO7 (traceability).
- Worklog entries:
  - A1, A2, A3 (merged);
  - A5 (#17);
  - A7, A6 (on mocks);
  - A10 (#19).
  - `TODO(C, E)`: their audit and alert entries.
