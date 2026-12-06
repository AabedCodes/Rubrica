"""Agent-side MCP tools (C3; TB-8, process 6; C21, C32, C33).

Each call opens a Streamable HTTP session to the MCP server with the agent's capability
token in the Authorization header, calls one tool and closes. The token comes from
AgentContext at call time: it is never in the tool's arguments or in the model's messages.
The server is stateless (C2), so a fresh session per call costs one extra round trip and
means a revoked token or a pause stops the agent at its next call.

What goes back to the model is the tool's structured result, or {"error": "<code>"}:
transport problems become E_AUTH (401) or E_INTERNAL, never exception text.
"""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import anyio
import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from backend.agents.common.context import AgentContext
from backend.llm.types import ToolSpec

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 30.0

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


def load_mcp_tools(
    ctx: AgentContext,
    allowed: set[str] | frozenset[str],
    *,
    transport_factory: TransportFactory | None = None,
) -> dict[str, McpTool]:
    """The agent's MCP tools: the server's tool list, filtered to the agent's own allow-list.

    C9 (runtime pinning) will hash this list against MCP_TOOLS_SHA256 here."""

    async def fetch():
        async with _session(ctx, transport_factory) as session:
            return await session.list_tools()

    listed = anyio.run(fetch)
    return {
        t.name: McpTool(
            ToolSpec(t.name, t.description or "", dict(t.input_schema)),
            transport_factory=transport_factory,
        )
        for t in listed.tools
        if t.name in allowed
    }
