# E5: Capability tokens for agents

- **Author:** B (@omaaryouussef); E5 was reassigned from E to Omar on 30 Nov
- **Date finished:** 2026-12-05
- **PR / commits:** PR not opened yet; branch `B/E5-capability-tokens`, stacked on `B/E6-audit-library` (mint and revoke are audited with E6's `append()`)
- **Threats / controls:** C32 (token rules), C21 (identity from the token), C30 (pause and kill switch refuse tokens), C31 (each step runs as its own DB role); R6; TB-8; supports B5 (token-scope suite), T-05, T-06
- **Feeds report sections:** §2 (C32, C21 rows), §3 (evidence), §5/§6 (identity table, revocation on pause), §7 (identities in the audit trail)
- **AI assistance:** Claude Code (desktop app, Claude Opus 5.5) wrote the library, the tests and this entry, from a plan B approved. Every line still needs a human review (policy §5).

## What was done

`backend/identity/tokens.py`:
- `SCOPES`: each token kind's tool list, copied from `01-interfaces.md` §5. A token can be minted with a subset, never more.
- `mint(db, kind, …)`: 32 random bytes (base64url); stores only `HMAC-SHA256(pepper, token)`; 10-minute delegate tokens; grading tokens need an explicit TTL up to 4 hours; audited as `mint_token` with kind, scopes and TTL, never the token.
- `verify(raw, audience=…)`: returns a `TokenContext` (with `session_context()` for the MCP server's RLS) or `None`.
- `revoke_for(db, user_id | run_id | course_id)`: for logout, run end and pause; audited as `revoke_tokens` with the count.
- `TokenMaskFilter`: masks 43-character token-shaped strings and `Bearer …` values in log records.

## How

D's grants decide where each step runs:
- **Mint:** the web role, in a system context whose RLS course is the token's course. That's also what lets the mint's audit row through the `audit_log` insert policy.
- **Verify:** the MCP role, in two short transactions:
  1. a **system** context to find the token by hash (the only context where `rubrica_mcp` may read tokens);
  2. the **token's own** context (student or instructor of that course, or grading run) to read the course's pause row and the global kill-switch row.

  If either row can't be read, the token is refused (fail closed). This means a delegate token stops working as soon as its subject is no longer enrolled.
- **Revoke:** web, in a system context (logout, pause); the grading role, in its run context (run end).

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| `HMAC-SHA256(pepper, token)` | `sha256(pepper + raw)` as plan §E5 sketches | Same idea; HMAC is the standard keyed construction and avoids length-extension concerns |
| Scopes may be a subset of the kind's table, never more | Free scopes chosen by the caller | Makes "no student token with `store_proposed_grade`" a code rule (B5) |
| Delegate TTL 10 minutes, also the maximum | Caller chooses freely | §4.2; a delegate token is refreshed per chat turn |
| Grading TTL required, at most 4 hours | Fixed TTL; no cap | §4.2 says end of run plus 5 minutes, which only the caller knows; the cap is a starting value for runaway runs |
| `mint()` checks that the transaction's RLS course equals the token's course | Let the caller pass any context | **Found while testing:** the `audit_log` insert policy requires `course_id IS NOT DISTINCT FROM` the context course, so a mismatch would fail later with an unclear RLS error |
| Audit rows use the context's course | The revoked tokens' course | Same policy; for logout (no course in context) the row has no course |
| Verify in two transactions | One transaction | `rubrica_mcp` can read tokens only as system and course pause rows only as a member or grading run (D's 0007 policies) |
| Refuse when a pause row isn't visible | Treat a missing row as "not paused" | Fail closed (C30); covers subjects who left the course |
| Same `None` for every refusal | Reason codes | Callers answer only `E_AUTH` (C33); the reason isn't told to the caller |
| Token shape checked before any lookup | Look up anything | Malformed input never reaches the database |

## Deviations from the plan or `01-interfaces.md`

- HMAC instead of a plain peppered hash (see Decisions); `01-interfaces.md` §4.2 only says "only its SHA-256 is stored", which still holds in spirit. Not changed in this PR.
- `verify()` takes the raw token and audience only, as plan §E5 sketches; it opens its own `rubrica_mcp` sessions, so only the MCP server (`DB_ROLE=rubrica_mcp`) can call it.

## Identity table (report §5/§6)

From `deploy/docker-compose.yml` on 5 Dec.

| Identity | Kind | How it authenticates | Database role | What it can reach |
|---|---|---|---|---|
| Student | user | password; session cookie, CSRF | via web (`rubrica_web`, RLS as student) | own course data, own submissions and released grades |
| Instructor | user | password + TOTP (C27); re-auth for releases (C28) | via web (RLS as instructor) | own courses; approves releases, keys, appeals |
| `web` | service | `X-Service-Auth` secret `service_auth_web` | `rubrica_web` | mints and revokes tokens; holds `token_pepper`, `session_secret`, `totp_encryption_key` |
| `grading-agent` | agent | grading-run capability token to MCP; `service_auth_grading_agent` | `rubrica_grading` (run-scoped RLS) | its run's data; the model via `llm-proxy` (`llm_api_key`) |
| `chat-agent` | agent | student-delegate token to MCP | **none** | MCP tools in its token's scopes only; the model (`llm_api_key`) |
| `instructor-agent` | agent | instructor-delegate token to MCP | **none** | MCP tools in its token's scopes only; the model (`llm_api_key`) |
| `mcp-server` | service | verifies tokens (`token_pepper`) | `rubrica_mcp` | D2–D5 through RLS in the token's context |
| `fetcher` | service | `service_auth_grading_agent` | `rubrica_fetch` | inserts web snapshots; public web via `web-proxy` |
| `ingestion` | service | internal only | `rubrica_ingest` | materials, chunk inserts |
| `release` | service | `service_auth_web` | `rubrica_release` | releases grades and drafts; SMTP to Mailpit |
| `parser` | service | none (no network) | none | the parse volumes only |
| `migrate` | system | owner password | `rubrica_owner` | everything; migrations only, never at runtime |

## Evidence

`tests/unit/test_capability_tokens.py`, 28 tests (15 test functions, some parametrised):
- **Without a database:**
  - the scope table matches §5;
  - out-of-policy mints are refused before any write: a student token with `store_proposed_grade`, extra scopes, a long TTL, a missing grading TTL, an unknown kind;
  - malformed tokens and other audiences are refused without a lookup;
  - the log filter masks tokens and bearer values but keeps UUIDs and hashes.
- **On the disposable test database:**
  - each kind mints and verifies with its own context;
  - only the 64-character HMAC is stored;
  - the mint is audited without the token;
  - expired and unknown tokens are refused;
  - logout revokes all of that user's delegate tokens, and only theirs;
  - run end revokes the run token from the grading role;
  - a paused course and the kill switch refuse tokens, which work again after resume;
  - a token whose subject isn't enrolled is refused;
  - minting in a transaction for another course raises.
- **Mutation check:** disabling the revocation check, the pause check or the scope-subset rule each made exactly the matching tests fail; restored afterwards.
- With the test database: **202 passed, 1 skipped** (network). `make test` without it: 122 passed, 81 skipped. `make lint` clean; `check_pins` PASS.

## Open items

- **C2 (Nour):** the MCP middleware calls `verify(raw, audience="mcp-server")` and answers `E_AUTH` on `None`; it opens tool sessions with `ctx.session_context()`; the `rubrica_tool` wrapper checks `scope in ctx.scopes`.
- **E4 (Omar):** web mints per chat turn and per grading run in `SessionContext("system", course_id=…)`, calls `revoke_for(user_id=…)` on logout and `revoke_for(course_id=…)` on pause; install `TokenMaskFilter` on every service's root logger.
- **C4/C5 (Nour):** the grading harness calls `revoke_for(run_id=…)` at run end in its grading-run context.
- **E (Aabed):** the three agents share one `llm_api_key` secret; plan §E5 asks for a key per agent where the provider allows it (C10).
- **B5:** the token-scope suite can build on these fixtures; the end-to-end checks (`E_SCOPE` from the MCP server, token absent from model context and logs) need C2.
