"""MCP server, process 6 (01-interfaces.md §5). Streamable HTTP at /mcp on the internal network.

Built on the SDK's low-level Server, not MCPServer (the old FastMCP): we validate arguments
ourselves in backend.mcp_server.wrapper so that a validation failure returns a fixed code and
never echoes input back to the model (C33).

Stateless JSON mode: every POST carries its own bearer token and is verified on its own, so no
MCP session outlives a revocation or a pause (C30) and no session is shared between tokens.
"""

import json
import logging
import os

import anyio
import uvicorn
from mcp import types
from mcp.server.lowlevel.server import Server
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse
from starlette.routing import Route

from backend.identity.tokens import TokenMaskFilter
from backend.mcp_server.auth import STATE_KEY, CapabilityAuth
from backend.mcp_server.errors import error_body
from backend.mcp_server.tools import tool_manifest
from backend.mcp_server.wrapper import dispatch

log = logging.getLogger(__name__)

SERVICE_HOST = "mcp-server"  # Compose service name; agents call http://mcp-server:8000/mcp


def _result(body: dict, *, is_error: bool) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(body, sort_keys=True))],
        structured_content=body,
        is_error=is_error,
    )


async def list_tools(ctx, params) -> types.ListToolsResult:
    return types.ListToolsResult(
        tools=[
            types.Tool(name=t["name"], description=t["description"], input_schema=t["input_schema"])
            for t in tool_manifest()
        ]
    )


async def call_tool(ctx, params: types.CallToolRequestParams) -> types.CallToolResult:
    request = ctx.request
    token = getattr(getattr(request, "state", None), STATE_KEY, None)
    if token is None:  # unreachable behind CapabilityAuth; fail closed anyway
        return _result(error_body("E_AUTH"), is_error=True)
    outcome = await anyio.to_thread.run_sync(dispatch, token, params.name, params.arguments)
    return _result(outcome.body, is_error=outcome.is_error)


server = Server("rubrica-mcp", on_list_tools=list_tools, on_call_tool=call_tool)


async def healthz(request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def build_app(port: int = 8000):
    allowed_hosts = [f"{SERVICE_HOST}:{port}", f"127.0.0.1:{port}", f"localhost:{port}"]
    starlette_app = server.streamable_http_app(
        streamable_http_path="/mcp",
        json_response=True,
        stateless_http=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=allowed_hosts,
            allowed_origins=[],
        ),
        host="0.0.0.0",  # noqa: S104 - container port on the internal network only
        custom_starlette_routes=[Route("/healthz", healthz, methods=["GET"])],
    )
    starlette_app.add_middleware(CapabilityAuth)
    return starlette_app


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    for handler in logging.getLogger().handlers:
        handler.addFilter(TokenMaskFilter())
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(build_app(port), host="0.0.0.0", port=port, log_level="info")  # noqa: S104


if __name__ == "__main__":
    main()
