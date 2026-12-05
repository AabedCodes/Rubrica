"""Capability-token check in front of every MCP request (01-interfaces.md §4.2, §5; C32, C30;
TB-8, F-flows into process 6).

Pure ASGI middleware: every HTTP request except GET /healthz needs
`Authorization: Bearer <token>`, verified with backend.identity.tokens.verify() for this
server's audience. A refusal is 401 {"error": "E_AUTH"} with no reason given; the reason
stays server-side. The verified TokenContext goes in scope["state"]["rubrica_token"], where
the tool handler reads it: identity never comes from the request body (C21).

Verification runs on every request, so a revoked token or a pause (C30) stops an agent at
its next call, not at the next session.
"""

import json
import logging
import os

import anyio

from backend.common import audit
from backend.db.session import SessionContext, session
from backend.identity import tokens

log = logging.getLogger(__name__)

STATE_KEY = "rubrica_token"
OPEN_PATHS = frozenset({"/healthz"})
_DENIED = json.dumps({"error": "E_AUTH"}).encode()


def audience() -> str:
    return os.environ.get("MCP_AUDIENCE", tokens.AUDIENCE)


def _bearer(scope) -> str | None:
    for name, value in scope.get("headers", ()):
        if name == b"authorization":
            scheme, _, raw = value.decode("latin-1").partition(" ")
            return raw.strip() if scheme.lower() == "bearer" else None
    return None


def _audit_refusal(had_token: bool) -> None:
    try:
        with session("rubrica_mcp", SessionContext("system")) as db:
            audit.append(
                db,
                actor_kind="agent",
                actor_id="unknown-agent",
                action="mcp_auth",
                decision="denied",
                reason_code="E_AUTH" if had_token else "no_token",
            )
    except Exception:
        log.exception("audit of a refused MCP request failed")


class CapabilityAuth:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope.get("path") in OPEN_PATHS:
            await self.app(scope, receive, send)
            return
        raw = _bearer(scope)
        token = None
        if raw is not None:
            token = await anyio.to_thread.run_sync(lambda: tokens.verify(raw, audience=audience()))
        if token is None:
            await anyio.to_thread.run_sync(_audit_refusal, raw is not None)
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"www-authenticate", b"Bearer"),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": _DENIED})
            return
        scope.setdefault("state", {})[STATE_KEY] = token
        await self.app(scope, receive, send)
