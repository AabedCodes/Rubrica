"""The agent loop shared by the grading, chat and instructor agents (C3; R1, C30).

One loop means the limits, the pause check (inside GuardedClient), the tool allow-list and
the per-step hook behave the same in every agent.

- `tools` is the agent's own allow-list. A tool call outside it gets {"error": "E_SCOPE"}
  without reaching any server; the MCP server checks the token's scopes independently.
- A tool that raises gets {"error": "E_INTERNAL"}: nothing from the exception goes back
  to the model (C33). Paused and BudgetExceeded raised inside a tool (e.g. by the grader
  call in grade_submission) stop the loop instead.
- Limits raise LimitHit. Paused / BudgetExceeded from the model adapter propagate. The
  caller (each agent's harness, not the model) decides what happens to unfinished work.
"""

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from backend.agents.common.context import AgentContext
from backend.llm.errors import BudgetExceeded, Paused
from backend.llm.types import Role, ToolSpec

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Limits:
    max_steps: int
    max_seconds: float
    max_output_tokens: int


class LimitHit(Exception):
    """A step or time limit was reached. `reason` is "steps" or "time"."""

    def __init__(self, reason: str, steps: int) -> None:
        super().__init__(reason)
        self.reason = reason
        self.steps = steps


@dataclass(frozen=True)
class LoopResult:
    text: str | None
    steps: int


class Tool(Protocol):
    spec: ToolSpec

    def run(self, arguments: dict, ctx: AgentContext) -> dict: ...


def run_loop(
    *,
    client,
    role: Role,
    system: str,
    messages: list[dict],
    tools: dict[str, Tool],
    limits: Limits,
    ctx: AgentContext,
    clock: Callable[[], float] = time.monotonic,
) -> LoopResult:
    """Call the model until it answers without tool calls. `messages` is extended in place."""
    started = clock()
    specs = [t.spec for t in tools.values()] or None
    for step in range(limits.max_steps):
        if clock() - started > limits.max_seconds:
            raise LimitHit("time", step)
        out = client.complete(
            role=role,
            system=system,
            messages=messages,
            tools=specs,
            max_output_tokens=limits.max_output_tokens,
            ctx=ctx.call_context(),
        )
        if not out.tool_calls:
            messages.append({"role": "assistant", "content": out.text})
            ctx.on_step(step, messages, out)
            return LoopResult(text=out.text, steps=step + 1)
        messages.append(
            {"role": "assistant", "content": out.text, "tool_calls": list(out.tool_calls)}
        )
        for call in out.tool_calls:
            result = _run_tool(tools.get(call.name), call.name, call.arguments, ctx)
            messages.append(
                {"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)}
            )
        ctx.on_step(step, messages, out)
    raise LimitHit("steps", limits.max_steps)


def _run_tool(tool: Tool | None, name: str, arguments: Any, ctx: AgentContext) -> dict:
    if tool is None:
        return {"error": "E_SCOPE"}  # not on this agent's allow-list
    if not isinstance(arguments, dict):
        return {"error": "E_INVALID_ARGS"}
    try:
        result = tool.run(arguments, ctx)
    except (Paused, BudgetExceeded):
        raise  # stop signals from a model call inside the tool (C30, C10)
    except Exception:
        log.exception("agent tool %s failed", name)  # never the arguments: model-written
        return {"error": "E_INTERNAL"}
    return result if isinstance(result, dict) else {"error": "E_INTERNAL"}
