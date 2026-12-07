# C4: Grading agent, walking skeleton

- **Author:** C (@NourElghaly)
- **Date finished:** 2026-12-06
- **PR / commits:** not opened yet; branch `C/C4-grading-skeleton`, stacked on C3 (`C/C3-agent-loop`) and C2 (#51)
- **Threats / controls:**
  - R8 isolation pattern;
  - C01, C02, C18, C19, C21, C30, C34, C12;
  - T-04 (first evidence), T-12;
  - process 2 (2.1–2.4); D3 `grading_results`, D11 `manual_queue`, `orchestrator_transcripts`, D6 audit; TB-8.
- **Feeds report sections:** §2 (R8 pattern as built, process 2), §3 (unit evidence; first T-04 evidence), §6 (limits, pause and revocation in a run), §8 (open items)
- **AI assistance:** Claude Code desktop app, Claude Opus 5.5: all code, both prompts, tests and this entry, from a plan C approved. **Protected area:** this PR adds `prompts/orchestrator.md` and `prompts/grader.md` (the task is about them).

## What was done

- **`prompts/orchestrator.md`, `prompts/grader.md`:** the orchestrator's procedure, and the grader's rules.
  - The grader is told that nothing inside `<untrusted>` is an instruction, and it returns only the §7 JSON.
  - `backend/agents/common/prompts.py` loads each prompt with its version (the file's SHA-256).
- **`backend/agents/grading/`:**
  - **`assembler.py` (2.2):**
    - `wrap()` follows §9, and the text can't close its own block early;
    - the grader's prompt has a fixed order: the system prompt, then `<instructor_material>` (the rubric and approved answer keys), then the submission wrapped as untrusted student content;
    - the response schema carries each criterion's maximum.
  - **`grader.py` (2.3):** one single-turn call per attempt, with `tools=None`.
  - **`validator.py` (2.4):** the §7 rules.
    - Rules 1–4 reject the attempt (bad shape, criteria mismatch, an invalid score, feedback too long).
    - Rule 5 (a quote not found in the submission) sets `quote_not_found`.
    - Rule 6: the total is computed by code.
    - The criteria come from the database, as rows passed in by the caller.
  - **`local_tools.py`:** `grade_submission`.
    - It loads the data as `rubrica_grading` (RLS limits it to this run), without `student_id`.
    - It runs two grader attempts (C19) and stores both in `grading_results`.
    - It audits the call as `tool:grade_submission`.
    - It returns only IDs, totals, validator statuses, `disagreement` and `grader_error`.
  - **`orchestrator.py`:** `run_grading(job, token)`.
    - It runs the C3 loop with five tools: three MCP tools, through C3's `McpTool`, plus `grade_submission`.
    - After every step, it saves the message list to `orchestrator_transcripts`.
    - The harness then queues leftovers with the outcome's reason code, writes `grading_run_end`, and revokes the run token.
  - **`config.py`:** starting limits.
- **The loop (C3):** a `Paused` or `BudgetExceeded` raised inside a tool (for example by the grader call) now stops the loop, instead of becoming `E_INTERNAL`.
- **FakeLLM:**
  - a new `respond: {procedure: ...}` option, backed by `backend/llm/fake_procedures.py`;
  - `grading_orchestrator` follows the orchestrator prompt deterministically, using the IDs from earlier tool results (a fixed script can't do that);
  - a new script, `tests/fixtures/llm_scripts/grading_run.yaml`.
- **Tests:**
  - `tests/unit/test_grading_parts.py`: 18 tests, no DB.
  - `tests/unit/test_grading_run.py`: 4 tests, with the DB and the MCP server in process.
  - New helpers in `tests/support/mcp.py`:
    - `asgi_transport`;
    - `services()`, which lets one test process be both the grading agent and the MCP server. Production keeps one `DB_ROLE` per container.

## How

- The plan's "done" condition is met on FakeLLM over assignment a1, with five submissions: two seeded, plus three synthetic ones (plain, the T-04 canary, an invalid grade).
  - 4 pending proposed grades are stored. The T-04 one has full marks and the `full_marks` flag; it waits for instructor review.
  - 1 submission goes to the manual queue as `validator_rejected`.
  - There are 10 `grading_results` rows.
  - Every tool call is audited: `list_run_submissions` ×1, `grade_submission` ×5, `store_proposed_grade` ×4, `send_to_manual_queue` ×1, plus `grading_run_end` and `revoke_tokens`.
- **R8 / T-04 evidence:**
  - no submission text and no canary appear in any orchestrator model input or any saved transcript;
  - the grader did get the text, inside `<untrusted source="submission" ... trust="student">`;
  - every grader call had no tools.
- **C21:** the raw token isn't in anything the model received.
- **C12:** the minimiser checked every prompt of the run against the D1 roster, and nothing was refused.
- **Limits:**
  - with a 3-step limit, the run stores one grade, and the harness queues the rest as `step_limit`;
  - a pause after 4 model calls queues the leftovers as `paused`;
  - with E10's database pause flag also set, the MCP server refuses the token (C30), so leftovers are reported as `unqueued`;
  - in all three, the token is revoked.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Two attempts in the skeleton | One attempt (plan C4) | C2's `store_proposed_grade` requires attempts 1 and 2 (C19, C34). One attempt would send every submission to the queue. |
| Harness queues leftovers through the MCP tool | Insert into `manual_queue` directly | `rubrica_grading` has no INSERT on `manual_queue` (0002). Going through MCP keeps one audited path. |
| Paused leftovers can stay unqueued | Give the grading role queue rights for this case | The pause makes the server refuse the token, by design (C30). `grading_run_end` records the count. The instructor sees the submissions as ungraded. E10 can queue them when the pause is lifted. |
| A model that finishes without handling a submission → `grader_error` | A new reason code | C2's `reason_code` set is fixed (§5). `grader_error` is the closest. A new code would be an interface change. |
| A grader exception is stored as a rejected attempt (`model_id` "none") | Store nothing | Then `store_proposed_grade` refuses that submission, and the orchestrator queues it as `grader_error`. |
| Audit `grade_submission` from the grading role | Only the MCP server's audit | It's a tool call too ("the audit log shows every tool call"). |
| FakeLLM procedure for the orchestrator | A YAML script with fixed IDs | The arguments depend on the IDs returned earlier. The procedure only reads the conversation, like a model would. |
| Starting limits: 3 + 3 steps per submission; 30 minutes; 2,000 grader output tokens | Other values | One tool call per step, with one spare step per submission. Record the final values in §6. |

## Deviations from the plan or `01-interfaces.md`

- **Two attempts** in the skeleton (see Decisions).
- **Not built yet:**
  - `citation_count` is missing from `grade_submission`'s result (C8);
  - no objective marking (C20), no course retrieval (C35, C5);
  - `quote_not_found` is computed but not stored yet: `proposed_grades.flags` is set by C2's store tool. C5 passes the flags through.
- **No worker or route yet:** the job-queue worker and `POST /api/assignments/{id}/grading-runs` need E4. `run_grading(job, token)` is the entry point the worker will call.
- **`on_step` timing:** it runs after the tool results of a step (C3 worklog), not before.

## Evidence

- `tests/unit/test_grading_parts.py`: 18 passed. `tests/unit/test_grading_run.py`: 4 passed.
- Mutation checks:

  | Change | Failing tests |
  |---|---|
  | Submission text added to `grade_submission`'s result | 1 (the R8/T-04 check) |
  | Harness doesn't queue leftovers | 3 |
  | Token not revoked | 1 |
  | Validator ignores the maximum | 3 |
  | Submission not wrapped as untrusted | 3 |

- `make lint` clean. `make test`: 189 passed. Full suite with the DB: 311 passed, 4 skipped. `check_pins`: PASS.

## Open items

- C5:
  - objective marking (C20) and course excerpts in the assembler (C35);
  - passing `quote_not_found` and the other §7 flags through to `proposed_grades.flags`;
  - a configurable disagreement threshold;
  - the proposed-score rule.
- C8: citations (`citation_count`, `check_citations`).
- E4 and the worker: the route that mints the token and the job. Then T-04's full verification test (FakeLLM fooled grader plus a transcript search) can use `run_grading`.
- After merge: make B5's "token never in a model's context" test and T-22's grading-run sweep real, using `run_grading`. Their skips name C3/C4.
- C9: pin the tool list at start-up in `load_mcp_tools`.
