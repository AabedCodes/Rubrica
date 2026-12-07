# C5: Grading agent, full version

- **Author:** C (@NourElghaly)
- **Date finished:** 2026-12-06
- **PR / commits:** PR not opened yet; branch `C/C5-grading-full`, stacked on `C/C4-grading-skeleton`
- **Threats / controls:** T-04, T-03, T-01, T-45; C20, C35, C36, C23, C01, C02, C19
- **Feeds report sections:** §2 (grading agent design), §3 (C20, C35, C36 evidence), §6 (run limits)
- **AI assistance:** Claude Code (Claude Opus 5.5) wrote all of this PR under the direction of C's teammate B (Omar), who approved the plan and chose how the flags are stored: the objective marker, key-overlap check, assembler search, validator and `grade_submission` changes, migration 0011, the `store_proposed_grade` flag merge, the grader-prompt and `01-interfaces.md` edits, the tests and this entry.

## What was done

- **Objective marking (C20).** Objective criteria are marked by code in `backend/agents/grading/objective.py` and never reach a model. A choice must match exactly, ignoring case and surrounding spaces. A number must fall within the key's tolerance. A missing answer scores 0. The total is the open scores plus the objective marks, computed by code.
- **Course search in the assembler (C35).** The assembler searches the course material itself. The query comes from the assignment title and the open criteria's labels only. It returns up to 6 published excerpts from this course, each wrapped as `course_material` or `third_party_material` before the submission (C01). The orchestrator never sees them.
- **Two new flags (C36).** `feedback_contains_key_text` uses an 8-word shingle overlap check in `backend/agents/common/key_overlap.py`, which C6's chat check (C23) can reuse. It and `quote_not_found` are stored per attempt in a new `grading_results.flags` column (migration 0011). `store_proposed_grade` merges those two names into `proposed_grades.flags`.
- **Unmarkable objective criteria.** If an objective criterion has no usable approved key, no grader is called for that submission. Both attempts are stored as rejected with reason `objective_key_missing`, so the only way forward is the manual queue.
- **Grader prompt.** `prompts/grader.md` now explains the course-excerpt blocks, and says quotes must come from the submission.

## How

- `grade_submission` (`local_tools.py`) now loads every criterion with its kind, the keys' `expected` values and the submission's `objective_answers`. It marks the objective criteria, runs the course search through RLS as `rubrica_grading`, and passes the objective marks and key texts to the validator.
- The embedding function is injected (`run_grading(..., embed=)`). By default it loads the verified local BGE model on first use.
- If the search fails, the submission is graded without excerpts and the failure is logged. The audit row records how many excerpts the grader saw.
- An objective-only assignment never calls a model: both attempts are the code marks.
- The audit row for `tool:grade_submission` now also records each attempt's rejection reason.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Per-attempt flags in a new `grading_results.flags` column, merged by `store_proposed_grade` | defer the two flags; let the MCP server read answer keys with a grading-run token | B's choice. The MCP server must not read keys with a grading-run token (T-01). Only the grading agent can compute these flags, and C34 means only the server writes `proposed_grades` |
| The server copies only `quote_not_found` and `feedback_contains_key_text` from a result row, and only when the value is `true` | copy every flag in the row | `full_marks` and `disagreement` stay server-computed, so a result row can't supply them |
| An unusable objective key sends the submission to the manual queue (`objective_key_missing`) | score 0; let the grader mark it | scoring 0 would penalise the student for the instructor's missing key; the plan says a model never marks objective items |
| 6 excerpts; query = title plus open-criterion labels, capped at 500 characters | include the instructions; include the submission | the plan's starting value; the submission must not steer the search (C35); 500 is `search_for_grading`'s own limit |
| Retrieval failure: grade without excerpts | stop the run | excerpts are background; the rubric and key are the standard |
| 8-word shingles; keys shorter than 8 words aren't checked | 5 words; check short keys too | the plan's starting value; short keys like "B" would flag ordinary feedback. Paraphrase passes, which is the known T-01 gap |
| Objective scores stored in `grading_results.scores` next to the open scores | a separate column | the total is then the sum of `scores`, which is easy to audit; `disagreement` ignores them because both attempts carry the same objective marks |

## Deviations from the plan or `01-interfaces.md`

- **`01-interfaces.md` is changed in this PR.** §3 adds `grading_results.flags`, and §7 says where each flag is computed. D (schema) and C2's owner need to review it.
- **`store_proposed_grade` changed.** It is in `backend/mcp_server/tools.py`, a protected file, and now merges the two agent flags.
- **No `citation_count` yet.** `grade_submission` still doesn't return `citation_count` (§5). Citations come in C8.
- **Plan items not in this PR:**
  - **The grading worker** (`worker.py`). `rubrica_grading` has no grants on `jobs`. Nothing defines how the run token reaches the worker yet: the plan says "encrypted or as a reference". The route that would create the job (`POST /assignments/{id}/grading-runs`) isn't built. All three should be designed together in the route task.
  - **The per-run token budget.** It waits for E9's budget caps.
  - **Pause path and orchestrator transcripts.** C4 already built and tested both: the harness queues leftovers, and transcripts are written after every step. C5 changes neither. When the course is paused in D1, the MCP server refuses the token, so leftovers are reported as `unqueued`, not queued.

## Evidence

- **`tests/unit/test_grading_full.py`** runs on FakeLLM against the real database and the in-process MCP server. It checks that:
  - every submission's total is 2 (open, half marks) plus its objective mark (2 or 0), on both attempts;
  - the attempt whose feedback copies the key is flagged on its result row and on the proposed grade, and no other submission is;
  - every grader call saw the published excerpt, wrapped as `course_material`, but never the pending one and never the objective criterion;
  - the orchestrator saw no excerpt, no submission text and no key;
  - when the objective key has no `expected` value, every submission goes to the manual queue with `objective_key_missing`, and no grader is called.
- **`tests/unit/test_grading_c5_parts.py`** covers:
  - the marking rules;
  - unusable keys;
  - the overlap check, including copying, ordinary vocabulary, paraphrase and short keys;
  - the rubric-only query;
  - excerpt order and wrapping;
  - the validator total and the new flag;
  - the server merging only the two allowed flags.
- `make lint`: passes. `make test`: 334 passed, 4 skipped. The skips are the network admission test, the 2 browser tests that need `npm ci`, and T-18 runtime pinning, which waits for C9.

## Open items

- **The grading worker and the route**, together with how the token reaches the worker and the job grants (C, E, D).
- **`citation_count` and `citation_not_supported`** come in C8.
- **Tuning.** The shingle size and the excerpt count are starting values; tune them with live runs (C12).
- **Token budget per run.** Waits for E9.
- **Review stack.** This branch is stacked on `C/C4-grading-skeleton`, which is on `C/C3` and `C/C2`. Merge those first.
- **Migration number clash.** D's open branch `d/D3-grade-release` also adds a migration 0011 (`0011_grade_release.py`). Whichever merges second must renumber its file and set `down_revision` to the other's. If D3 merges first, rename this one to `0012_grading_result_flags.py` with `down_revision = "0011"`.
