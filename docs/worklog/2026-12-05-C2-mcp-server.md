# C2: MCP server skeleton

- **Author:** C (@NourElghaly)
- **Date finished:** 2026-12-05
- **PR / commits:** #51, 302722f; stacked on E5 (#50, `B/E5-capability-tokens`) and E6 (#49)
- **Threats / controls:** T-12, T-04 (tool descriptions), T-05, T-06, T-16 (dependency admission); C17, C21, C30, C32, C33, C34; TB-8; process 6, D1, D6, D11
- **Feeds report sections:** §2 (architecture: process 6 and TB-8), §3 (verification evidence for T-12, C33, C34), §5/§6 (agent identity and tool access), §8 (open items)
- **AI assistance:** Claude Code desktop app, Claude Opus 5.5: all code, tests, snapshot and this entry, from a plan C approved. The dependency decisions (pinning older transitive versions, accepting the httpx2 name-similarity flag) were made by the humans.

## What was done

- `backend/mcp_server/`: the MCP server for process 6. It has the token check (`auth.py`), the single tool wrapper (`wrapper.py`), fixed error codes (`errors.py`), the three grading-run tools (`tools.py`), their descriptions (`descriptions.py`) and the HTTP app (`app.py`).
- Every call takes the same path: verify the token, then check the scope, then validate the arguments (Pydantic, `extra="forbid"`), then open an RLS session from the token, then run the tool, then write an audit row in the same transaction. Every failure returns `{"error": "<code>"}` and nothing else.
- C17 snapshot of the tool manifest (names, descriptions, input schemas): `tests/unit/snapshots/mcp_tools.json`.
- `mcp==2.3.0` added. Compose `mcp-server` now runs `python -m backend.mcp_server.app` instead of the placeholder.

## How

- **`auth.py` (`CapabilityAuth`)** is pure ASGI middleware. Each request except `GET /healthz` needs `Authorization: Bearer`. The middleware checks it with `tokens.verify(raw, audience=$MCP_AUDIENCE)` in a worker thread, on every request.
  - A refusal is `401 {"error":"E_AUTH"}`, and the middleware writes a denied audit row (system context, `actor_id="unknown-agent"`).
  - On success it puts the `TokenContext` in `scope["state"]["rubrica_token"]`.
  - The SDK passes the Starlette `Request` for the same scope to the handler as `ctx.request`. That is how `call_tool` gets the token, so identity never comes from the JSON-RPC body (C21).
- **`app.py`** uses the SDK's low-level `Server(on_list_tools=..., on_call_tool=...)` with `streamable_http_app(json_response=True, stateless_http=True)`.
  - DNS-rebinding protection is on, with allowed hosts `mcp-server:8000`, `127.0.0.1:8000` and `localhost:8000`.
  - `/healthz` is a custom route.
  - The uvicorn log handlers get E5's `TokenMaskFilter`.
- **`wrapper.dispatch(token, name, args)`** does the work, in this order:
  1. Unknown tool, or tool not in `token.scopes`: `E_SCOPE`.
  2. Arguments fail validation: `E_INVALID_ARGS`. Arguments that aren't a dict, or have more than 16 keys, also fail here.
  3. Opens `session("rubrica_mcp", token.session_context())`, runs the tool, then calls `audit.append(...)` in the same transaction.
  - On a `ToolError` or any exception, the transaction rolls back. A denied audit row is then written in a fresh transaction, and only the code is returned.
  - Audit `actor_id` is `grading-agent`, `chat-agent` or `instructor-agent` (from the token kind). `on_behalf_of` is the token's subject or run, `course_id` is the token's course, and `action` is `tool:<name>`.
- **Tools** are plain `fn(db, token, args) -> dict`, registered in `TOOLS` with their argument model and scope, so none of them can skip a wrapper step.
  - `list_run_submissions` returns the submission IDs of the run's assignment.
  - `store_proposed_grade(result_ids=[a, b])`:
    - both results must be visible in this run (RLS), else `E_NOT_FOUND`;
    - they must be the same submission, attempts 1 and 2, neither `rejected`, with no pending grade already, else `E_INVALID_ARGS`;
    - it then inserts a pending `proposed_grades` row with flags `disagreement` (any criterion more than 1 point apart) and `full_marks` (both totals equal the summed `max_points`).
  - `send_to_manual_queue(submission_id, reason_code)` requires the submission to belong to the run's assignment, else `E_NOT_FOUND`, then inserts a D11 row.
- Inserts generate their UUIDs client-side. `rubrica_mcp` has INSERT but no SELECT on `manual_queue` (0002), so `INSERT … RETURNING` would be refused. E6 does the same for `audit_log`.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Low-level `Server`, our own validation | `MCPServer` (formerly FastMCP) with typed tool functions, as plan §C2 sketched | In SDK 2.x, FastMCP was renamed `MCPServer`. Its automatic argument validation returns pydantic error text, which can echo the input back to the model (C33). We need the fixed codes. |
| Stateless HTTP, JSON responses | Stateful sessions with SSE | Every POST carries and re-verifies its own token, so a revocation or pause (C30) takes effect on the next call, and no MCP session is shared between tokens. Our agents don't need server-initiated messages. |
| Middleware returns `E_AUTH` for every token failure | Distinct `E_AUDIENCE` / `E_PAUSED` | `tokens.verify()` returns `None` without a reason, by design, so a caller can't probe why it was refused. See deviations. |
| Invalid-argument audit rows record only key names | Record redacted values | Values may be injection text. Key names (e.g. `score`) are enough to see T-12 attempts. |
| `store_proposed_grade` refuses a second pending grade for the same submission | Replace the old one | Retried runs can't overwrite a pending grade quietly. The instructor sees the first one. |
| Disagreement threshold 1 point | 0.5; a percentage | Plan §7's starting value. C5 makes it configurable with the other flags. |
| Dependency pins: `mcp==2.3.0`. Constraints: `cryptography==50.0.2`, `httpcore2==2.16.2`, `httpx2==2.16.2`, `opentelemetry-api==1.45.2`, `sse-starlette==3.7.0`, `uvicorn==0.54.0` | Take the latest versions uv picked | The admission check returned REVIEW for the latest versions because they were less than 14 days old (T-16). The humans chose "pin older". Each pinned version returned PASS. |
| Accept `httpx2` despite REVIEW (name similarity to `httpx`) | Avoid the SDK | It is the official MCP SDK's HTTP client (github.com/pydantic/httpx2), and it was already in `main`'s lock through huggingface-hub (D4). B reviewed and accepted it. |

### Admission check results (run before `uv add`, 5 Dec 2026)

| Package | Version | Result |
|---|---|---|
| mcp | 2.3.0 | PASS |
| mcp-types, starlette, pydantic and the other new transitive packages | as locked | PASS |
| httpx2 / httpcore2 | 2.16.2 | httpx2: REVIEW (name similarity only, accepted). httpcore2: PASS |
| uvicorn | 0.54.0 | PASS (latest was REVIEW: age) |
| sse-starlette | 3.7.0 | PASS (latest was REVIEW: age) |
| cryptography | 50.0.2 | PASS (latest was REVIEW: age) |
| opentelemetry-api | 1.45.2 | PASS (latest was REVIEW: age) |

The full outputs were shown to the humans in the session before `uv add`. `backend/uv.lock` was regenerated by `uv lock`, never edited by hand.

## Deviations from the plan or `01-interfaces.md`

- **§5 error codes:** `E_AUDIENCE` and `E_PAUSED` are never returned. A wrong audience, a pause or a kill switch all give `E_AUTH` (HTTP 401), because `verify()` hides the reason. I propose rewording §5 so that `E_AUTH` covers "bad, expired, revoked, wrong-audience or paused token", and `E_AUDIENCE`/`E_PAUSED` are either dropped or reserved. `01-interfaces.md` is **not** changed in this PR; the section owners decide.
- **§5 `list_run_submissions`:** "submission IDs for the token's run" is implemented as the submissions of the run's assignment (`token.assignment_id`). A run grades one assignment, so these are the same today. If runs ever grade a subset, this needs a run-membership table.
- **Plan §C2:** the FastMCP sketch is outdated for SDK 2.x (see Decisions).
- **Constraints effect on D4:** `httpx2==2.16.2` also holds back D's embedding stack (huggingface-hub). The full suite passes. Flagged for D (Maha).

## Evidence

- `tests/unit/test_mcp_server.py`: 31 tests (on the disposable DB, except the first three).
  - **C21:** no argument names an identity or course. All schemas have `additionalProperties: false`. Another run's results return `E_NOT_FOUND`. Other courses' or assignments' submissions can't be queued.
  - **C34:** `store_proposed_grade` takes only `result_ids`. Two distinct IDs are required, a second proposal is refused, the row is pending, and an audit row is written with the course and `grading-agent`.
  - **T-12:** an extra `score: 100` returns `E_INVALID_ARGS` and stores nothing. The audit row records the key `score` but not the value `100`.
  - **C32:** student and instructor delegate tokens get `E_SCOPE` on grading tools, and so does an unknown tool.
  - **C33:** `CANARY-C33-5e1d` in values, keys, oversized input and non-dict input is never echoed. An internal exception returns `E_INTERNAL` only.
  - **Over HTTP:** `/healthz` is open. Requests with no token, a malformed token or a Basic token get 401. A tool call returns `structuredContent`. A validation error over HTTP doesn't echo.
  - **C30:** a token revoked between two calls gets 401 on the second.
  - Flag computation for `disagreement` and `full_marks` is tested.
- `tests/unit/test_mcp_tool_snapshot.py` (C17): the manifest must equal `tests/unit/snapshots/mcp_tools.json`. To regenerate after review, run `python -m tests.unit.test_mcp_tool_snapshot`.
- Mutation checks:
  - removing the scope check in `dispatch` made 2 tests fail;
  - removing `extra="forbid"` made 3 tests fail (including the snapshot).
- `make lint` is clean. `make test`: 126 passed, 109 skipped. Full suite with `RUBRICA_D1_TEST_PORT`: 234 passed, 1 skipped (network). `check_pins`: PASS.
- `make up` (with `WEB_PORT=18080 MAILPIT_UI_PORT=18025` because the default ports are taken on this machine): `rubrica-mcp-server-1` is healthy. A POST to `http://mcp-server:8000/mcp` from the chat-agent container with no token returned `401 {"error": "E_AUTH"}`.

## Review follow-up (2026-12-06)

Review of #51 (@JoudyElGayar) found a race: `store_proposed_grade` counted existing proposed grades and then inserted, so two parallel calls could both store one.

- **Fix:** it now takes `pg_advisory_xact_lock` on the submission ID before the count. The lock is released when the transaction ends.
- **Alternative rejected:** a unique constraint on `proposed_grades.submission_id`. It needs a migration, and D's release work may want more than one row per submission (for example, after a rejected grade).
- **Test:** `test_c34_parallel_proposals_for_one_submission_store_only_one`. A second call waits for the first transaction, then gets `E_INVALID_ARGS`. It fails without the lock.
- **AI assistance:** Claude Code (Claude Opus 5.5) wrote the fix, the test and this note.

## Open items

- C6/C7 add the delegate tools (`search_course_material`, `get_my_feedback`, `open_appeal` and the instructor tools) through the same `ToolDef` registry. Each one changes the C17 snapshot.
- `E_RANGE` and `E_RATE` are unused. There is no rate limiting per token yet; it could go in `CapabilityAuth`. This is a residual risk (§8) until then.
- C5 adds the other §7 flags and makes the disagreement threshold configurable.
- B5's token-scope suite can build on the `mcp` fixture in `test_mcp_server.py`.
- CI's OSV scan must confirm `cryptography 50.0.2` has no open advisory. If it has one, move to the next release older than 14 days.
- Get an answer on the §5 error-code wording from the `01-interfaces.md` owners.
