# Rubrica system card

**Status: 2026-12-08**, for the code on `main` plus branches `C/E9-limits-and-tests` and `B/D6-course-routes`. Owner: A. For engineers and operators.

Everything below is built unless it is marked **not built** or **partly working**. Facts that must come from an owner are marked `TODO(<owner>)`. No figure here comes from a real model.

---

## 1. System overview

Rubrica is an agent-assisted grading system for one university course setting.

- **Purpose.** Help an instructor grade written assignments faster without giving up control of the grade. AI agents propose grades, answer students' questions about course material, and draft assignments and grade changes. A human approves everything that affects a student's record.
- **Users.**
  - Instructors create assignments, rubrics and answer keys, review and approve grades, and decide appeals.
  - Students submit work, see released grades and feedback, ask questions, and appeal.
- **Deployment.** A local Docker Compose stack on a member's laptop (services and networks: [`01-interfaces.md`](../01-interfaces.md) §2). Synthetic data only. Email goes to Mailpit, never to a real mail server.
- **State today.** The whole workflow runs end to end: create, publish, submit, grade, approve, email, appeal. **A scripted model answers every model call**, because no provider keys were available. The instructor agent has an API but no chat screen.

## 2. Models and components

| Component | Status | Detail |
|---|---|---|
| Embedding model `BAAI/bge-small-en-v1.5` | Built | Runs locally; revision and hashes pinned in [`aibom/models.lock`](../aibom/models.lock) (`5c38ec7c…`, MIT licence) |
| Hosted model for the agents | Planned | **Not in use.** The adapter has only the scripted model; a real provider needs an adapter and a key (C10) |
| Model adapter `backend/llm/` | Built, roster check partly working | Every call is checked for role, pause and budget, and audited. Roster check **partly working** (section 6) |
| Agents `backend/agents/` | Built | Grading (orchestrator, isolated grader, evidence checker), student chat, instructor agent |
| MCP server `backend/mcp_server/` | Built | The agents' only way to the data tools |
| Web app `backend/app/` and React front end `frontend/` | Built | Sign-in, all course screens, safe rendering of model text |
| Release service `backend/release/` | Built | The only service that can release grades, publish, or accept answer keys |
| Ingestion, parser, retrieval | Built | The parser has no network and no credentials |
| Citation fetcher `backend/fetcher/` | Built | Behind `web-proxy`; HTTPS only |
| Database | Built | PostgreSQL 18 with pgvector, one role per service, row-level security |
| Third-party packages | Built | Admission check, hash-locked lockfiles, pinned images and actions. Versions: CycloneDX SBOM from `make sbom` or CI |

## 3. Capabilities and authority

### What each agent can do

From [`01-interfaces.md`](../01-interfaces.md) §5.

| Agent | Acts for | Tools | Can change |
|---|---|---|---|
| Grading orchestrator (2.1) | one grading run | `list_run_submissions`, `store_proposed_grade`, `send_to_manual_queue`; local `grade_submission`, which also runs the citation check in code | inserts **pending** proposed grades and manual-queue rows only |
| Quarantined grader (2.3), evidence checker (2.6) | — | **none**: the adapter refuses tools for these roles | nothing; their output is validated by code |
| Chat agent (3) | one signed-in student | `search_course_material`, `get_my_feedback`, `open_appeal` | inserts an appeal for that student only |
| Instructor agent (4) | one signed-in instructor | `get_assignment`, `list_appeals`, `draft_assignment`, `draft_answer_key`, `propose_grade_change` | inserts drafts and **pending** proposals only |

**No tool releases a grade, publishes anything, sends email, changes a released grade, or reads answer keys for students.** Agents get short-lived tokens bound to the MCP server and one course, never a user's session (C21, C32).

### Actions that need human approval (R10)

| Action | Who approves | Why the line is here |
|---|---|---|
| Releasing grades | Instructor, after re-entering a TOTP code within 5 minutes (C28) | A released grade is what a student acts on, and the grader reads untrusted text, so its score is only a proposal |
| Publishing an assignment | Instructor, re-auth | Students see the rubric, whose maximums bound every score (C02) |
| Accepting an answer key | Instructor, re-auth | The key decides objective marks (C20) and must never reach students (T-01) |
| Deciding an appeal or grade-change proposal | Instructor, re-auth, on a screen showing database values (C25) | The appeal is written by the student and the rationale by an AI; neither may change a grade alone (T-02) |
| Publishing uploaded course material | Instructor, after reading the extracted text (C04) | Approved material becomes searchable, so it is a path for injected text (T-03) |
| Grading a manual-queue item | Instructor, re-auth | It releases a grade |

## 4. Data

- **Stored** in PostgreSQL inside the stack (tables in [`01-interfaces.md`](../01-interfaces.md) §3.1). Row-level security is enabled and forced on the course-scoped tables. Retention: `TODO(D)`.
- **Read by agents:**
  - Submissions, by the grader only, wrapped as untrusted.
  - Course material and blog content, through retrieval. The grader never searches the blog (C24).
  - Cited web pages, fetched by the sandboxed fetcher at addresses chosen by code, not a model (T-07, T-08).
- **Sent to the model provider, once there is one:** prompts built from rubric, key, submission and material excerpts; chat messages; instructor-agent requests. No provider is in use, so its retention terms aren't settled (R7).
- **Seed data provenance:** [`docs/seed-data.md`](seed-data.md).
  - Faker names under `example.edu`, with a fixed seed.
  - Team-written course material.
  - A team-written chapter standing in for a third-party source.
  - Answer keys marked with `KEYMARK` strings.
  - Harmless canaries in `seed/canaries/`.

## 5. Intended use and out-of-scope use

**Intended:** a course team grading written assignments against structured rubrics, with an instructor reviewing every proposed grade before release.

**Out of scope:**
- High-stakes exams without human grading.
- Scanned or handwritten work (the parser extracts text, not images).
- Releasing grades without review.
- Real student data.
- Any course whose instructor can't review the volume of proposed grades.

## 6. Known limitations and failure modes

| Limitation | What it means | Measured |
|---|---|---|
| A believable but wrong score inside the rubric's range (T-37, accepted) | Human review is the control | Not measured |
| A grader fooled by hidden instructions (T-04) | It can still give full marks; the grade stays pending and flagged | 5 of 5 fooled grades stayed pending (scripted model). How often a real model is fooled: not measured |
| **Prompts aren't checked for names** (T-22, FINDING-C11-01, open) | A name typed in an answer or chat message would reach the provider. Don't use with real students until it's fixed | Shown by a test that is expected to fail |
| A paraphrased answer key in chat | The reply check finds copies only. The chat agent has no access to keys | No key text reached the chat model |
| Hidden text that extraction drops | The review screen shows what the grader read, not the whole file | Not measured |
| Message and upload counters are in memory | A restart of `web` resets them; the daily budget is in the database | — |

## 7. Security controls summary

Every control, location, test and result is in the [traceability matrix](matrix/traceability.csv). The main ones:

| Defence | Main threats | Status |
|---|---|---|
| The grader reads student text and has no tools; the orchestrator has tools and never sees student text (R8, C18, C35) | T-03, T-04 | Built |
| Code checks every score and marks objective answers (C02, C20); grades are stored by result ID (C34) | T-04, T-12 | Built |
| Human approval with a fresh TOTP code, enforced by the release service (R10, C05, C28) | T-02, T-04, T-31 | Built |
| Flagged grades are approved one at a time, next to the text the grader read (C36) | T-04, T-47 | Built |
| Short-lived agent tokens, row-level security and one database role per service (C21, C31, C32) | T-05, T-19, T-23 | Built |
| No key access for the chat agent, and a check on its replies (C03, C23) | T-01 | Built |
| Model text shown without images or raw HTML; release emails without model text (C07, C08) | T-09, T-10, T-11 | Built |
| Isolated parser; fetcher that blocks internal addresses (C06) | T-07, T-08, T-15 | Built |
| Message, upload and token limits; course pause and kill switch (C10, C30) | T-25, T-26, T-45 | Built |
| Pinned and scanned supply chain; pinned tool list (C14 to C17) | T-15 to T-18, T-36 | Built |

## 8. Monitoring and incident response

- Every tool call, model call and human decision is in the hash-chained audit log. Instructors see their course's rows in the audit view.
- Four alerts appear there: course budget at 80% and 100%, answer-key text in a reply, and a changed tool list.
- **Not built:** the monitor job, alert emails and the other alert rules (E11).
- To stop the agents: an instructor pauses the course, or an operator runs `scripts/kill_switch.py`. Steps are in the [runbook](runbook.md).

## 9. Reporting issues

See [`docs/disclosure.md`](disclosure.md).

## 10. Change log

| Date | Change | By |
|---|---|---|
| 2026-11-27 | First draft, with built, in-review and planned status from `main` at `cfaa661` (after #14–#16 merged) | A |
| 2026-12-05 | Statuses updated from `main` at `436885e`: A5–A7 screens, SBOM (E8), audit chain (D); C1, C2, E5, E6 in review | A |
| 2026-12-08 | Rewritten for the finished build: agents, routes, limits, open T-22 finding. Written by Claude Code (Claude Opus 5.5); A to review | B |
