# C3: Agent loop harness

- **Author:** C (@NourElghaly)
- **Date finished:** 2026-12-06
- **PR / commits:** not opened yet; branch `C/C3-agent-loop`, stacked on C2 (#51; local C2 now includes `main` with C1)
- **Threats / controls:**
  - C30 (limits, pause), C32 (the agent's own tool allow-list), C33 (fixed error codes back to the model), C21 (identity and token never in messages);
  - R1 agent loop;
  - TB-8 (agent → process 6).
- **Feeds report sections:** §2 (agent architecture, R1), §6 (how agents are stopped: limits, pause, revocation), §3 (unit evidence)
- **AI assistance:** Claude Code desktop app, Claude Opus 5.5: all code, tests and this entry, from a plan C approved.

## What was done

- **`backend/agents/common/context.py`:** `AgentContext`.
  - It holds the actor, the course, who the agent acts for, the prompt version, the MCP URL, the raw token, and an `on_step` hook.
  - The token is excluded from `repr` and comparison.
  - `call_context()` builds C1's `CallContext`.
- **`backend/agents/common/loop.py`:** `Limits`, `LimitHit(reason, steps)`, `LoopResult` and `run_loop`, as the plan sketches them, with these changes:
  - a tool that raises gets `{"error": "E_INTERNAL"}`, and arguments that aren't a dict get `E_INVALID_ARGS`;
  - the final text answer is appended to the messages too, so the transcript is complete;
  - the clock can be injected, for tests.
- **`backend/agents/common/mcp_tools.py`:**
  - `McpTool` makes one SDK session per call (Streamable HTTP), sending `Authorization: Bearer <token>` taken from the context.
  - `load_mcp_tools(ctx, allowed)` builds the tool list from the server's `list_tools`, filtered to the agent's allow-list. C9's runtime pinning will go here.

## How

- The SDK client turns any HTTP error into a generic `MCPError` and drops the status code. `McpTool` therefore records status codes with an httpx2 response hook. A 401 (revoked, expired or paused token) becomes `{"error": "E_AUTH"}`; anything else is logged and becomes `E_INTERNAL`.
- Tests run the real MCP server app in-process: an `httpx2.ASGITransport` with the app's lifespan entered. So the SDK client, `CapabilityAuth`, the wrapper and RLS are all exercised without a network.
- `anyio.run` per call keeps the loop synchronous. The server is stateless, so the only cost of one session per call is an `initialize` round trip each time.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| One MCP session per tool call | One session per run | The server is stateless (C2). A revocation or pause shows up on the very next call. No session state to manage. |
| Tool specs come from the server's `list_tools`, filtered by the agent's allow-list | Hard-code the specs in each agent | The agent sends the model exactly what the server serves, which is the list C9 will pin. The allow-list stays a separate check. |
| A tool exception becomes `E_INTERNAL` with no detail | Re-raise | Exception text may contain model-written input (C33). The loop goes on, and the model can only queue the work. |
| The `LimitHit` and `Paused` exceptions propagate | Return a status | The harness, not the model, decides what happens to unfinished work (plan C4/C5). |

## Deviations from the plan or `01-interfaces.md`

- The plan's sketch calls `ctx.on_step` before the tool results are appended. Here it runs after them, so each transcript row holds the whole step. No interface change.

## Evidence

- `tests/unit/test_agent_loop.py`: 10 passed. It covers:
  - tool results going back to the model, and `on_step` after each step;
  - the step limit and the time limit;
  - an unlisted tool getting `E_SCOPE` with no call made;
  - a failing tool getting `E_INTERNAL` with no detail;
  - a pause raising before the model is called;
  - the token not appearing in `repr` or in anything the model saw;
  - MCP tools filtered from the live server;
  - an MCP validation error returned as a code;
  - a revoked token giving `E_AUTH` at the next call.
- Mutation checks:

  | Change | Failing tests |
  |---|---|
  | No time check | 1 |
  | Exception text returned to the model | 1 |
  | No 401 → `E_AUTH` mapping | 1 |
  | Token appended to tool messages | 4 |

- `make lint` clean. `make test`: 171 passed. Full suite with the DB: 289 passed, 4 skipped.

## Open items

- C4 uses this loop for the grading orchestrator. C6 and C7 will use it for the chat and instructor agents.
- C9: pin the `list_tools` hash in `load_mcp_tools`.
