# §7 Governance

**Status: draft (A10), checked against `main` at `436885e` (5 Dec).** Owner: A. Contributors: C (audit-trail writes), E (audit storage, alerts).

Every mechanism below is marked:
- **built:** on `main`;
- **in review:** an open PR;
- **on mocks:** front end committed, backend not built;
- **planned:** designed, not built.

Facts still to come from owners are `TODO(<owner>)`.

This section covers the system card, the audit-trail design and the disclosure statement.

## 7.1 System card

The system card is `docs/system-card.md` (A10, merged in #19). It marks every component and control as built, in review or planned. `TODO(A)`: a one-paragraph summary here once its owner `TODO`s are filled.

## 7.2 Audit-trail design

**Goal (SO7).** Anyone reviewing a disputed grade can trace it from the released score back to every input and every decision, and can show the record wasn't changed afterwards.

**Status summary (5 Dec):**
- **Built (D1, D's migrations 0002, 0003 and 0008):**
  - the `audit_log` table with every §8 column;
  - insert-only grants for every runtime role, plus an append-only trigger that rejects `UPDATE`, `DELETE` and `TRUNCATE`;
  - the hash chain itself, computed by a database trigger on every insert (below);
  - two services already write rows: the citation fetcher (`backend/fetcher/service.py`) and material publication (`backend/release/publication.py`).
- **In review:**
  - the audit library and chain verifier (E6, #49: `backend/common/audit.py`, `scripts/verify_audit_chain.py`);
  - audited token minting and revocation (E5, #50);
  - one audit row per MCP tool call, allowed or denied (C2, #51);
  - one record per model call, logged until it can use the library (C1, #48).
- **Planned:** the web app's decision routes (approval, appeals, pause) that write human-decision rows, and the alert rules (E11).
- **On mocks:** the instructor's audit view (A7, merged in #23), which already shows rows, chain status, alerts and before/after values.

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
| `prev_hash`, `hash` | `hash = SHA-256(prev_hash ‖ (to_jsonb(row) − prev_hash − hash)::text)`, timestamps in UTC; set by the database, never by the caller | tamper evidence |

Human-decision rows designed by the front end:
- score changes at approval, with before and after values (A5, merged in #17);
- appeal decisions, draft acceptance and rejection, manual grades, pause and resume (A7, on mocks).

### How the chain works (built: D's migration 0008)

- **One writer path.** A `BEFORE INSERT` trigger on `audit_log` locks the single `audit_head` row, sets the new row's `ts`, `prev_hash` and `hash`, and moves the head forward. Callers can't supply a hash: whatever they send is overwritten.
- **Strict order.** Because the head row is locked, inserts are serialised. `ts` is the later of the clock and the previous row's time plus one microsecond, so ordering by `(ts, id)` always reproduces the chain order, even under concurrent writers.
- **Genesis.** The first row's `prev_hash` is 64 zeros.
- **No silent edits.** The append-only trigger rejects `UPDATE`, `DELETE` and `TRUNCATE` for every role. Tampering therefore needs the owner role and a disabled trigger, which is exactly what the verifier is there to catch.

**Writing rows (in review, #49).** Services call `backend.common.audit.append()` inside the same transaction as the action, so an action and its audit row commit or roll back together. `append()`:
- replaces every string longer than 64 characters in the arguments with its length and SHA-256 (`redact()`);
- refuses free text in `result_summary` (IDs, codes and counts only);
- generates the row ID itself, because most runtime roles can insert into `audit_log` but not read it.

The agent's original scores stay in `grading_results`, which is what BO2 compares against.

### Who can write, read and check it

- **Write (built):** every runtime role has `INSERT` on `audit_log`, and the append-only trigger stops `UPDATE`, `DELETE` and `TRUNCATE` (§3.2, D1). The rows themselves come from:
  - the fetcher and material publication (built);
  - the MCP server, for every tool call, and token minting and revocation (in review, #51 and #50);
  - the web app's decision routes, for human decisions (planned).
- **Read (built in the database; route planned; screen on mocks):** only `rubrica_web` has `SELECT`, and row-level security limits it to instructors of the row's course. The other runtime roles, including the agents' MCP role, can't read the log. Instructors see it through `GET /courses/{id}/audit` (planned) and the audit view (A7, on mocks); students can't read it. Operators use the owner role during incident response.
- **Check (in review, #49):** `verify_chain()` and `scripts/verify_audit_chain.py` recompute every hash **in Python**, without calling the database's own hash function, so a replaced database function can't vouch for a tampered row. The verifier:
  - reads rows in `(ts, id)` order with timestamps rendered in UTC;
  - reports the first row whose `prev_hash` or `hash` doesn't match;
  - compares the last hash with `audit_head`, which catches rows deleted from the end;
  - exits 0 when intact and 1 when broken, so a scheduled job can alert on it.

  #49's tests tamper with a row, delete a middle row, delete the last row and replace the database's hash function; each case is reported (evidence for T-32). `TODO(E)`: where the verifier runs (on demand, in the monitor job, or both).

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

The disclosure statement is `docs/disclosure.md` (A10, merged in #19). It covers:
- where to report: the repository's private vulnerability reporting, which is **not enabled yet** (`TODO(repo admin)`);
- what to include;
- best-effort commitments (acknowledgement time `TODO(team)`);
- what we ask of reporters (synthetic data, canaries only, no testing of other teams).

## 7.4 Feeds and sources

- Controls: C25, C28, C36 (human approval); R9 (audit log); SO7 (traceability).
- Worklog entries:
  - A1, A2, A3, A5 (#17, #30), A6 (#24), A7 (#23), A10 (#19, #32): merged;
  - D1 and the audit chain (D's migration 0008): merged;
  - E6 audit library and verifier (#49), E5 tokens (#50), C2 MCP server (#51), C1 model adapter (#48): in review;
  - `TODO(E)`: the alert entries (E11).
