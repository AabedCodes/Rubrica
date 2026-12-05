# Threat model: what changed since Milestone 1, and why

Owner: B. A running log, newest first, started 28 Nov 2026 (B7). It feeds report §1. Add a row the same day you notice something: a design change, a new threat, a re-rating with its evidence, or a gap a test found. Re-rate a threat only with a reason you can point to in code or a test result, and keep the M1 rating next to the new one.

**M2 revision (6 Dec 2026, B7).** `threats.csv` now has five more columns: `m2_likelihood`, `m2_impact`, `m2_risk`, `m2_level` and `m2_evidence`. The M1 columns are unchanged. `scripts/check_coverage.py` still gates on the M1 `level`, so lowering a rating can't take a threat out of the gate. Evidence marked "branch …, not merged" counts only once that branch merges. If it doesn't, put the M1 rating back. Rerunning `scripts/export_threats.py` regenerates the CSV from the M1 report. It would drop T-38 onward and the `m2_*` columns, so don't rerun it on this file.

## Re-rating summary (M1 → M2)

| Level | M1 | M2 |
|---|---|---|
| Critical | 7 | 4 |
| High | 23 (22 + T-38) | 10 |
| Medium | 18 (8 + T-39 to T-48) | 28 |
| Low | 0 | 6 |

Every lowered rating changes likelihood only, except T-15, where impact drops because the parser has nothing to steal. Each row's reason is in `m2_evidence`. Rows left unchanged say which component is still unbuilt: C6 chat, C7 instructor agent, C8 checker, E4 login and E9 limits.

## Gaps found by tests

| Date | ID | What | Found by | Affects | Owner | Status |
|---|---|---|---|---|---|---|
| 2026-12-05 | FINDING-C11-01 | The C12 minimiser works, but `get_client()` builds it with `empty_roster`, so in the shipped configuration no prompt is checked: a roster email reaches the model. A real loader can't be wired in yet because the agent DB roles (`rubrica_grading`, `rubrica_chat`) have no SELECT on `users` (0003: only `rubrica_web`, system context). Proposed: a narrow read-only SECURITY DEFINER function returning the roster strings for the caller's RLS course | `tests/verification/test_T22_data_minimisation.py` (1 strict-xfail test) | T-22 (C12) | C (loader), D (function in D1) | open |
| 2026-11-28 | FINDING-B4-01 | `rubrica_mcp` RLS policies limit rows to the token's course (`course_id = rubrica.course_id`) but don't check that the user is **enrolled** in that course. With a token naming the wrong course, an instructor of course 1 can read course 2's submissions and proposed grades; a student can read course 2's published assignments. The `_member()` helper in migration 0003 exists but isn't used for these policies. Token minting is then the only check, which goes against C31's "re-check rights at the resource" | `tests/authz/test_rls.py` (2 strict-xfail tests) | T-05, T-23 (C31, C21); widens the blast radius of any E5 minting bug | D | **fixed 1 Dec** (PR #40, migration 0007: restrictive `mcp_delegate_membership` policy); the 2 tests now pass as ordinary guards |
| 2026-11-28 | FINDING-E-CI-01 | D1's 13 database tests and every RLS check skipped in CI (no PostgreSQL in CI), so C31 had no CI evidence | B4 review | C31 evidence (§3) | B, E | fixed: `db-tests` job (PostgreSQL service container) |
| 2026-11-27 | FINDING-E-CI-02 | Frontend tests, lint and build never ran in CI | review of PR #17 | C07, C14 evidence | E | fixed in PR #22 (`frontend` job) |
| 2026-11-22 | FINDING-E2-01/02 | `web` and then (on Docker Desktop) `web` and Mailpit had an outbound route | `compose-smoke`, local `make up` | T-19, T-08 blast radius | E | fixed: edge proxy (PR #8); residual: edge egress on Docker Desktop only |

## Design changes since M1 (from `docs/plan/README.md` §1)

"Status" is what exists on `main` on 6 Dec 2026. Work that is only on a branch is named with that branch.

| Change | Why | Threats affected | Where | Status |
|---|---|---|---|---|
| C31: RLS plus one DB role per service | MCP server's role could read every course; re-check rights at the resource | T-05, T-23 | `backend/db/migrations/versions/0002_roles.py`, `0003_row_security.py`, `0007` | built |
| C32: agent tokens bound to the MCP server, short-lived, never forwarded, revoked at logout/run end | M1 never fixed token rules | T-05, T-21 | `backend/identity/tokens.py` (E5, PR #50) | built; scope suite on `B/B5-token-scope` |
| C33: MCP returns fixed error codes, never echoes request text | error text is an injection channel back into a model | T-02, T-03 | `backend/mcp_server/` (C2) | PR #51, not merged |
| C34: `store_proposed_grade` takes a checked result ID, never a score | the orchestrator could otherwise store any in-range score | T-04, T-12 | C2 | PR #51, not merged |
| C35: course-material search for grading moves into the context assembler; orchestrator never sees excerpts | planner–executor rule: planner never reads untrusted text; closes part of T-03 | T-03, T-04 | `backend/agents/grading/assembler.py` (C4) | branch `C/C4-grading-skeleton` |
| C36: review screen shows exactly the text the grader read, flags full marks/outliers/disagreement | hidden text visible; fights confirmation fatigue | T-04, T-37, T-47 | `frontend/src/pages/assignments/ReviewDetailPage.tsx` (PR #17) | built |
| C37: instructor agent gets `list_appeals`; audit and manual-queue screens | closes M1 gaps (no tool fetched appeals; D6, D11 never read) | T-02, T-32 | C, A (PR #54 audit trail) | audit screen built; `list_appeals` in PR #51 |
| `grade_submission` is a local tool in the grading agent; the citation check runs in code inside it (C8) | matches the Level 1 diagram; fixes M1 report §2.2; no model can skip the citation check | — | `backend/agents/grading/local_tools.py`, `citations.py` | built (#72) |
| Cited URLs extracted by code, not by the grader | no model decides which address the fetcher visits | T-07, T-08 (shrinks) | `backend/fetcher/url_policy.py` (D8) | built |
| Release email carries no model-written text | removes injected-link and header paths by design | T-11, T-33 (shrinks) | `backend/sinks/grade_email.py` (D3) | built |
| Parser in a container with no network and no credentials | a malicious parser library has nothing to steal | T-15 (blast radius) | `deploy/docker-compose.yml` `parser`; `scripts/egress_smoke.sh` | built |
| React SPA | adds an npm supply chain; moves part of C07 into the browser | T-10, T-16 | `frontend/`, `.npmrc`, ESLint HTML-sink rule (A3) | built |
| Egress proxies (`llm-proxy`, `web-proxy`) and the edge proxy | agents reach only the provider; fetcher only the public web; published ports on a no-secret container | T-08, T-19, T-43 | `deploy/proxy/` | built |
| Job queue (`jobs` table) | grading, ingestion and indexing run as background jobs | T-44 | D | built; no per-course limits |

### This week (2–6 Dec)

| Change | Why | Threats affected | Where |
|---|---|---|---|
| MCP server is stateless: every request carries its token and is re-checked | no session for a stolen session ID to ride on; a restart loses nothing | T-05, T-48 | C2 (PR #51) |
| Every token failure (expired, revoked, wrong audience, paused run) returns the same `E_AUTH` | the caller can't tell which check failed, so it can't probe them one by one | T-05, T-21 | E5; `tests/authz/test_tokens.py` |
| `grade_submission` writes its own audit row (`tool:grade_submission`) | a local tool would otherwise leave no trace in D6 | T-32 | `C/C4-grading-skeleton` |
| The grader gets two attempts at valid output, then the item goes to the manual queue | an injection that breaks the output format can't be retried forever; the item still reaches a human | T-04, T-45 | `backend/agents/grading/grader.py`, `validator.py` |
| Leftover items are queued by the harness, not the model, when a step or time limit is hit | the model can't skip the queue by stopping early | T-45, T-04 | `backend/agents/grading/orchestrator.py` (`QUEUE_REASON`) |
| Agent loop has step, time and tool-call limits; `Paused` and `BudgetExceeded` from a tool stop the run | a crafted submission can't keep the loop running | T-45 | `backend/agents/common/loop.py` (C3) |
| Test-only `services()` helper sets the DB role per service in in-process tests | tests run each service under its own role, as in deployment, not one superuser | test quality (C31 evidence) | `tests/support/mcp.py` |

## New threats (T-38 to T-48)

Each comes from the Week 7–13 lectures, checked against our build. The lecture source and controls are also in the row's `m2_evidence`. Ratings use the M1 scale (L×I; Critical 20–25, High 12–19, Medium 6–11, Low 1–5).

| ID | Threat | STRIDE | TB | L×I | Level | Lecture | Test | Owner |
|---|---|---|---|---|---|---|---|---|
| T-38 | Coding assistant is steered by repository text or reads a secret | T, I | TB-12 | 3×4=12 | High | W10L2 family 1; OWASP ASI01 | `test_T38_coding_assistant_rules.py` (this PR) | B |
| T-39 | Repo config runs code when a coding agent opens or tests the repo | E | TB-12 | 2×5=10 | Medium | W10L2 family 2 | none yet; could extend the T-38 test to fail on a new `.mcp.json`, devcontainer or `.vscode/tasks.json` | B |
| T-40 | Malicious extension, skill or MCP server installed for a coding assistant | T | TB-12 | 2×5=10 | Medium | W10L2 family 3; W9L1 rug pull; ASI04 | none (personal tooling, outside the repo; residual) | E |
| T-41 | CI job with write permissions runs PR or agent-written code | E | TB-12 | 2×5=10 | Medium | W11L2 defence 2; W10L2 | `test_T41_ci_permissions.py` (this PR) | B |
| T-42 | Secret leaks through container env, logs or agent transcripts | I | TB-9, TB-12 | 2×4=8 | Medium | W11L2 defence 4; W11L1 threat 1 | partly: `tests/authz/test_tokens.py` (no token in logs) | E |
| T-43 | Misconfigured egress lets an agent or service reach the internet | I | TB-9, TB-10 | 2×5=10 | Medium | W11L1 threat 1 | `scripts/egress_smoke.sh` (CI `compose-smoke`) | E |
| T-44 | One course's grading run starves another's in the job queue | D | TB-1, TB-14 | 3×3=9 | Medium | W9L1 LLM06; W11L1 threat 6 | none; needs per-course queue limits | D |
| T-45 | Crafted input drives the agent loop to run up cost | D | TB-3, TB-9 | 3×3=9 | Medium | W9L1 loop amplification, denial of wallet; W11L1 threat 6 | `tests/unit/test_agent_loop.py`, `test_grading_run.py` (branches `C/C3`, `C/C4`); budget caps wait for E9 | C |
| T-46 | Long chat pushes the system prompt out of effective context | T | TB-4 | 3×3=9 | Medium | W8L2 context expansion | none; chat agent (C6) not built | C |
| T-47 | Instructor approves fooled grades without reading them | T | TB-2 | 3×3=9 | Medium | W11L1 (approval is a mitigation, not a boundary); W8L2 | none; C36 flags exist, BO2 measures agreement | A |
| T-48 | MCP server attacked as an ordinary web service (no token, DNS rebinding) | S | TB-8 | 2×4=8 | Medium | W9L1 case study 3 | C2 401 and allowed-host tests (PR #51) | C |

### Examined and not added

| Candidate | Lecture | Why not a new row |
|---|---|---|
| Persistent memory poisoning | W8L2 | No agent keeps memory between runs, and chat transcripts aren't replayed into later sessions. Check again when C6 decides how chat history is stored. |
| MCP rug pull (tool description changes after approval) | W9L1 | We run our own MCP server and install no third-party one in production, so this is T-18. The coding-assistant version is T-40. |
| Chained tool exploitation (read tool output feeds a send tool) | W8L2 | No agent has an outbound tool. Email and exports are written by code, not the model (T-11, C08). |
| Wrong-course token honoured by the database | — | FINDING-B4-01, fixed in PR #40. Used as evidence for T-05 and T-23, not as a new threat. |

### Lecture coverage

Read for this revision: W7L1, W7L2, W8L2, W9L1, W10L2, W11L1, W11L2, W13L1. The W12, W14 and W15 slides weren't available, so threats from those weeks aren't checked yet.

### New diagram IDs

The revised diagrams are `dfd-l0.svg`, `dfd-l1.svg`, `dfd-l2.svg` and `dfd-pipeline.svg`. All four are drawn by `scripts/draw_dfd.py`; rerun it after editing. They keep every M1 ID, and the colour now means "who can edit the data going into this component". The new IDs are below. Process 8 (LLM API) is now drawn outside the system, behind TB-9, because the provider isn't ours.

| ID | Element | Diagram |
|---|---|---|
| 5.1 | Isolated parser (no network, no credentials) | L1 |
| 9 | LLM egress proxy (`llm-proxy`); every model call goes through it | L0 (note), L1, L2 |
| 10 | Web egress proxy (`web-proxy`); the fetcher's only route to E4 | L1, L2 |
| 11 | Edge proxy; every browser request comes in through it | L1 |
| 12 | Coding assistant | pipeline |
| 13 | CI (GitHub Actions) | pipeline |
| 14 | Review gate (CODEOWNERS, one approval) | pipeline |
| 15 | Build and deploy | pipeline |
| D12 | Job queue (`jobs` table) | L1, L2 |
| D13 | Repository (branches, PRs, issues) | pipeline |
| D14 | `main` branch and lockfiles | pipeline |
| D15 | Running images | pipeline |
| E7–E11 | Developer; package registries; action and image registries; model hub; outside contributors | pipeline |
| F41 | 1 → D12: job | L1 |
| F42 | D12 → 2 (2.1): grading job | L1, L2 |
| F43 | D12 → 5: ingestion job | L1 |
| F44 | 10 ↔ E4: page request, web page (F12 and F13 now end at 10) | L0, L1, L2 |
| F45 | 9 ↔ 8: prompt, completion (F36–F38 now end at 9) | L0, L1 |
| F46 | 5 → 5.1: uploaded file | L1 |
| F47 | 5.1 → 5: parsed text | L1 |
| F48 | D6 → 1: audit view (C37) | L1 |
| F49 | D11 → 1: manual-queue screen (C37) | L1 |
| F50 | 7 → D6: release audit row | L1 |
| F51–F64 | Build pipeline flows (task, proposed change, repo text, commits, PR head, packages, actions and images, check results, diff, merge, build, images, weights, issue and PR text) | pipeline |
| F2.14 | 2.2 → 6: course-material search query (C35) | L2 |
| F2.15 | 2.1 harness → D11: items left when a limit is hit | L1, L2 |
| F2.16 | 6 → 2.1: tool results | L2 |

These M1 flows have changed meaning:

- F17 (course excerpts) now goes to 2.2, not 2.1 (C35).
- F2.3 carries a submission ID only.
- F16 carries result IDs, never scores (C34).
- F25 now includes `list_appeals` (C37).
