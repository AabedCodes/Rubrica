"""Agent-side MCP tools (C3; TB-8, process 6; C21, C32, C33).

Each call opens a Streamable HTTP session to the MCP server with the agent's capability
token in the Authorization header, calls one tool and closes. The token comes from
AgentContext at call time: it is never in the tool's arguments or in the model's messages.
The server is stateless (C2), so a fresh session per call costs one extra round trip and
means a revoked token or a pause stops the agent at its next call.

What goes back to the model is the tool's structured result, or {"error": "<code>"}:
transport problems become E_AUTH (401) or E_INTERNAL, never exception text.
"""

import hashlib
import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from uuid import UUID

import anyio
import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from backend.agents.common.context import AgentContext
from backend.llm.errors import LLMError, Paused
from backend.llm.types import ToolSpec

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 30.0

# C17, T-18: hash of the reviewed tool list (names, descriptions, input schemas). The snapshot
# test prints the new value when a reviewed change needs one.
MCP_TOOLS_SHA256 = "c2939b966fdc8a0ab5def035d8f086d9fbcd1eb19485d14382b2f49dbba0c1c6"


class ToolListChanged(LLMError):
    """The MCP server offers tools that differ from the reviewed list."""

    reason_code = "tool_list_changed"


def tools_sha256(tools: list[dict]) -> str:
    """`tools`: name, description and input_schema of every tool the server lists."""
    ordered = sorted(tools, key=lambda t: t["name"])
    return hashlib.sha256(json.dumps(ordered, sort_keys=True).encode()).hexdigest()


# Test hook: an async context manager yielding an httpx2 transport (e.g. ASGITransport over
# the in-process app). None means a normal network transport.
TransportFactory = Callable[[], AbstractAsyncContextManager[httpx2.AsyncBaseTransport]]


@asynccontextmanager
async def _session(
    ctx: AgentContext, factory: TransportFactory | None, statuses: set[int] | None = None
) -> AsyncIterator:
    """`statuses` collects HTTP status codes: the SDK turns a 401 into a generic error."""

    async def note_status(response) -> None:
        if statuses is not None:
            statuses.add(response.status_code)

    async with _transport(factory) as transport:
        headers = {"Authorization": f"Bearer {ctx.token}"}
        kwargs = {"transport": transport} if transport is not None else {}
        hooks = {"response": [note_status]}
        async with (
            httpx2.AsyncClient(
                headers=headers, timeout=TIMEOUT_SECONDS, event_hooks=hooks, **kwargs
            ) as http,
            streamable_http_client(ctx.mcp_url, http_client=http) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            yield session


@asynccontextmanager
async def _transport(factory: TransportFactory | None):
    if factory is None:
        yield None
    else:
        async with factory() as transport:
            yield transport


class McpTool:
    def __init__(self, spec: ToolSpec, *, transport_factory: TransportFactory | None = None):
        self.spec = spec
        self._factory = transport_factory

    def run(self, arguments: dict, ctx: AgentContext) -> dict:
        statuses: set[int] = set()
        try:
            return anyio.run(self._call, arguments, ctx, statuses)
        except Exception:
            if 401 in statuses:
                return {"error": "E_AUTH"}  # revoked, expired or paused token (C30)
            log.exception("MCP call %s failed", self.spec.name)
            return {"error": "E_INTERNAL"}

    async def _call(self, arguments: dict, ctx: AgentContext, statuses: set[int]) -> dict:
        async with _session(ctx, self._factory, statuses) as session:
            result = await session.call_tool(self.spec.name, arguments)
        body = result.structured_content
        return body if isinstance(body, dict) else {"error": "E_INTERNAL"}


def _ask(ctx: AgentContext, factory: TransportFactory | None, request=None):
    """Open a session and run `request` in it. A refused token raises Paused."""
    statuses: set[int] = set()

    async def run():
        async with _session(ctx, factory, statuses) as session:
            return await request(session) if request else None

    try:
        return anyio.run(run)
    except Exception:
        if 401 in statuses:
            raise Paused("the MCP server refused the agent's token") from None
        raise


class TokenControls:
    """The pause check (C30) for agents without database access: before each model call, ask
    the MCP server whether the token still works. Pausing revokes it."""

    def __init__(self, ctx: AgentContext, factory: TransportFactory | None = None) -> None:
        self._ctx = ctx
        self._factory = factory

    def raise_if_paused(self, _course_id: UUID | None) -> None:
        _ask(self._ctx, self._factory)


def load_mcp_tools(
    ctx: AgentContext,
    allowed: set[str] | frozenset[str],
    *,
    transport_factory: TransportFactory | None = None,
) -> dict[str, McpTool]:
    """The agent's MCP tools: the server's tool list, filtered to the agent's own allow-list.

    Raises ToolListChanged before any model sees a tool if the whole list isn't the reviewed
    one (C9, C17, T-18). Agents hold a token only during a turn or run, so this runs then."""

    listed = _ask(ctx, transport_factory, lambda session: session.list_tools())
    seen = [
        {"name": t.name, "description": t.description, "input_schema": t.input_schema}
        for t in listed.tools
    ]
    if tools_sha256(seen) != MCP_TOOLS_SHA256:
        raise ToolListChanged("unexpected MCP tool list")
    return {
        t.name: McpTool(
            ToolSpec(t.name, t.description or "", dict(t.input_schema)),
            transport_factory=transport_factory,
        )
        for t in listed.tools
        if t.name in allowed
    }
