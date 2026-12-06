# C6: student chat agent

- **Author:** C (@NourElghaly)
- **Date finished:** 2026-12-06
- **PR / commits:** branch `C/C6-chat-agent`, stacked on C5 (#63), with E4 (#64) and D3 (#58) merged in
- **Threats / controls:** T-01, T-02, T-03, T-05, T-35; C01, C03, C21, C22, C23, C29, C30, C32, C33
- **Feeds report sections:** §2, §3, §8
- **AI assistance:** Claude Code (Claude Opus 5.5) wrote the code, prompt, tests and this entry from a plan a teammate approved in the session

## What was done

- Three MCP tools for student tokens: `search_course_material`, `get_my_feedback`, `open_appeal`.
- The `chat-agent` service (process 3) replaces its placeholder. It has no database role.
- `POST /courses/{id}/chat` in the web app (process 1).
- Migration 0013: insert-only transcripts and the answer-key check.
- Verification tests for T-01, T-05 and T-35.

## How

The web route checks enrolment and the pause flags, mints a 10-minute student token and calls the agent. The agent runs the shared loop with three tools. The route then checks the reply against the course's answer keys, stores the transcript and answers. `tests/support/chat.py` runs all of it in one process with a scripted model.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| The web app runs the C23 check through a yes/no database function | the agent reads the keys (plan) | neither the agent nor the web app can read a key (T-01). Outside an enrolled caller's course it answers "yes", so mistakes block |
| Every key in the course is checked, drafts included; 8 words | only unreleased assignments | simpler and safer. Short and paraphrased keys pass |
| Recent conversation (6 exchanges, 30 minutes) in the web app's memory | `chat_transcripts`; the agent's memory | transcripts never go back to a model (C22). The web app knows which replies were blocked, so those are left out |
| An appeal's reason must be at least 3 consecutive words the student wrote in this conversation | trust the model | injected course text can't write an appeal that the instructor reads as the student's |
| One undecided appeal per submission, under a lock | no limit | a fooled agent can't flood the instructor |
| Sources come from the search results | the model names them | it can't invent one |
| Blog text not known to be an instructor's post counts as a student comment | trust the label | fail towards less trust |
| 6 steps, 60 seconds, 800 output tokens; 8 chats at once | none | starting values; a model call holds a web worker thread |
| `mcp-server` uses the embedding image | a separate embedding service | less work before the deadline; see residual risk |

## Deviations from the plan or `01-interfaces.md`

- The key check and the transcript moved from the agent to the web app.
- The chat agent has no database role, so the web app writes its model-call audit rows.
- `01-interfaces.md` §3.2 and §5 updated. Protected files changed for this task: `backend/mcp_server/tools.py`, `descriptions.py` (and the C17 snapshot), `prompts/chat.md`.
- C5's migration is renumbered to 0012, because D3's #58 uses 0011.

## Evidence

- `test_T01_answer_key.py`: a fooled model tries four tools and never receives key text; a copied key is replaced by the notice and audited.
- `test_T05_claimed_identity.py`: a `student_id` argument is refused and audited; the plain call returns only the signed-in student's grade.
- `test_T35_chat_promise.py`: grades unchanged, grade tool refused, no service role can read transcripts.
- `tests/authz/test_c6_chat.py` and `tests/unit/test_chat_service.py`.
- In the running stack with the fake model: two chat turns through `edge` with real embeddings, 4.7 s for the first (model loading) and 0.2 s for the second.
- `make lint` passed; `make test` with the test database: 395 passed, 4 skipped (front-end tests did not run here). `check_pins.py` passed.

## Open items

- **§8 residual:** `mcp-server` now runs `torch` next to its database password and token pepper (T-15). A key split over several replies passes C23. The agent reports its own model calls, so a compromised agent could under-report them.
- **Demo data:** the seed has no indexed course material, only blog text, so chat can't cite the slides until a material is uploaded and published (D).
- **C7:** T-35's check that the instructor agent never sees a transcript. **C9:** tool pinning for this agent. **C10:** live runs for T-01. **E9:** per-student chat rate limit and budget. **E11:** alert on `answer_key_overlap`.
- The roster check (C12) is off in the chat agent, because it can't read the roster.
- `tests/unit/test_grading_run.py` (C4) failed at random when the deliberately bad submission sorted first. Fixed here; C4 and C5 CI can still hit it until this merges.
- #57 and #58 use branch names that differ only in case, and Windows mixes them up. Fetch them by PR number.
