# B5: Token-scope test suite

- **Author:** B (@omaaryouussef)
- **Date finished:** 2026-12-05
- **PR / commits:** not opened yet; branch `B/B5-token-scope`, stacked on C2 (#51)
- **Threats / controls:** C32, C30, C21, C33 (token kinds and scopes, revocation and pause, identity from the token, fixed error codes); TB-8; process 6, D1 (`capability_tokens`, `course_controls`), D6
- **Feeds report sections:** §3 (verification evidence for C32 and C30), §5/§6 (agent identity and tool access), traceability matrix rows for C32 and C30, §8 (open item: model-context check)
- **AI assistance:** Claude Code desktop app, Claude Opus 5.5: the whole test file and this entry, from the plan in `docs/plan/B-security-architect.md` §B5, which B approved.

## What was done

`tests/authz/test_tokens.py`: 21 tests plus 1 skip. Each one drives the real MCP server over HTTP (`CapabilityAuth`, then the wrapper, then RLS), with tokens from E5's real `mint()`.

| Plan item | Tests | Result |
|---|---|---|
| Expired token → `E_AUTH` | all three kinds, minted 40 minutes ago | 401 `E_AUTH`, and the refusal is audited |
| Revoked after logout | student token; bob's token still works | 401 at the next call |
| Revoked after run end | grading token, revoked by `rubrica_grading` | 401 at the next call |
| Revoked after pause | all three kinds via `revoke_for(course_id=...)`; also the `agents_paused` flag, for one course and for all (kill switch), lifted afterwards | 401, then 200 again once the flag is lifted |
| Another audience → `E_AUTH` | a server with `MCP_AUDIENCE=web` given an mcp-server token; D1 refuses to store a token for another audience | 401; `IntegrityError` on the `audience` CHECK |
| Student calls `store_proposed_grade`, `propose_grade_change`, `list_appeals` → `E_SCOPE` | every kind against every tool outside its scopes (8, 5 and 9 tools), including the ones not built yet | all `E_SCOPE`, each one audited |
| Grading token with another run's result IDs → `E_NOT_FOUND` | both IDs foreign, or one foreign; queueing another run's submission | `E_NOT_FOUND` |
| Token never in logs | allowed call, invalid args (the token used as values), scope error, internal error (with traceback), revoked token; `caplog` at DEBUG | the raw token isn't in any log record, audit row or `capability_tokens` row |
| Token never in a model's context | skip | needs a full agent workflow with FakeLLM (C3/C4) |

There are also two extra checks:
- a token minted with a narrower scope set can't call the rest of its kind's tools;
- a student probing `store_proposed_grade` with `score` gets `E_SCOPE`, not an argument error, so it learns nothing about the tool's arguments.

## How

- The tests reuse `tests/support/mcp.py` (from C11). A local `_mint` puts `DB_ROLE` back to `rubrica_mcp` after minting as `rubrica_web`, because `as_role` changes it for the whole process.
- Each revocation test first makes a call that succeeds. That way the 401 afterwards is caused by the revocation and not by a bad token.
- The log check uses pytest's capture handler, which has **no** `TokenMaskFilter`. So it shows the code never logs the token at all, not only that the token is masked when logged. The filter itself is covered by E5's unit tests.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Wrong audience tested as "server configured for another audience", plus the D1 CHECK | Insert a token row with `audience='web'` | D1 can't hold such a row (`CHECK audience = 'mcp-server'`), so the test proves that instead of working around it. |
| Full scope matrix instead of only the plan's three student cases | Only the three cases | Same cost, and it covers instructor and grading tokens too. A meta-test checks that the plan's three cases are in the matrix. |
| Unregistered tools count as audited through `tool:unknown` | Expect `tool:<name>` | The wrapper records unregistered names as `tool:unknown`, so a name a model makes up never becomes an audit action. The test counts E_SCOPE denials before and after. |
| Pause tested both ways (revocation and the flag) | Only `revoke_for(course_id)` | They are separate code paths in `verify()`. The flag also covers tokens minted during a pause. |
| The model-context check is a skip | `xfail` | It's unbuilt code (C3/C4), not a finding (B2 README). |

## Deviations from the plan or `01-interfaces.md`

- None in the code. As in C2, every token refusal is `E_AUTH` (401), because `verify()` doesn't say why. `E_AUDIENCE` and `E_PAUSED` from §5 are still unused (proposal in #51).
- The FakeLLM model-context check waits for C3/C4.

## Evidence

- `tests/authz/test_tokens.py`: 21 passed, 1 skipped (on the disposable DB, port 55432).
- Mutation checks: one control removed at a time, then the file reverted.

  | Control removed | Failing tests |
  |---|---|
  | Scope check in `dispatch` | 4 |
  | Expiry check in `verify` | 3 |
  | Revocation check | 6 |
  | Pause and kill-switch check | 2 |
  | Audience check | 1 |
  | `CapabilityAuth` logs the bearer value | 1 |

- `make lint` clean. `make test`: 128 passed. Full suite with the DB: 257 passed, 3 skipped. `check_pins`: PASS.

## Open items

- Make the model-context test real when C4's grading agent exists: run a full workflow with FakeLLM and search every recorder entry for the raw token.
- Rate limiting per token (`E_RATE`) is still unbuilt (C2 open item). Add a test here when it lands.
- A live check (`make up`): grep `docker compose logs mcp-server` for a token used during a run. It belongs with the demo rehearsal (B11).
