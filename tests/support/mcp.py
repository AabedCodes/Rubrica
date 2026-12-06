"""Shared helpers for tests that drive the MCP server (process 6): unit tests and B's
verification tests. Synthetic data only; tokens are minted with E5's real mint().
"""

from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

PROTOCOL_VERSION = "2025-06-18"


def mint(world, kind: str = "grading_run", **kw) -> str:
    """Mint as the web app would (rubrica_web, system context for the token's course)."""
    from backend.db import SessionContext
    from backend.identity import tokens

    ids = world.ids
    if kind == "grading_run":
        args = {
            "course_id": ids["course1"],
            "run_id": ids["run1"],
            "assignment_id": ids["a1"],
            "ttl": timedelta(minutes=30),
        }
    else:
        subject = ids["alice"] if kind == "student_delegate" else ids["instructor1"]
        args = {"course_id": ids["course1"], "subject_id": subject}
    args.update(kw)
    with world.as_role("rubrica_web", SessionContext("system", course_id=args["course_id"])) as db:
        return tokens.mint(db, kind, **args)


@contextmanager
def graded_submission(
    world, score1=3, score2=3, body: str = "Synthetic answer"
) -> Iterator[tuple[UUID, UUID, UUID]]:
    """A fresh a1 submission (new synthetic student in course1) with two accepted results
    in run1, scored on criterion_a1 (max 4). Yields (submission, result1, result2) and
    deletes everything it created afterwards."""
    from sqlalchemy import delete, insert

    from backend.db.models import (
        Enrollment,
        GradingResult,
        ManualQueueItem,
        ProposedGrade,
        Submission,
        User,
    )

    ids = world.ids
    student, sub, r1, r2 = uuid4(), uuid4(), uuid4(), uuid4()
    crit = str(ids["criterion_a1"])

    def result(rid, attempt, score):
        return {
            "id": rid,
            "run_id": ids["run1"],
            "submission_id": sub,
            "attempt": attempt,
            "scores": {crit: score},
            "total": Decimal(score),
            "model_id": "fake",
            "prompt_version": "test",
            "validator_status": "accepted",
        }

    with world.owner.begin() as conn:
        conn.execute(
            insert(User).values(
                id=student,
                email=f"s-{student.hex[:8]}@example.edu",
                display_name="Synthetic student",
                role="student",
                password_hash="!",
            )
        )
        conn.execute(
            insert(Enrollment).values(course_id=ids["course1"], user_id=student, role="student")
        )
        conn.execute(
            insert(Submission).values(
                id=sub,
                assignment_id=ids["a1"],
                student_id=student,
                body_text=body,
                sha256="test",
            )
        )
        conn.execute(insert(GradingResult), [result(r1, 1, score1), result(r2, 2, score2)])
    try:
        yield sub, r1, r2
    finally:
        with world.owner.begin() as conn:
            conn.execute(delete(ProposedGrade).where(ProposedGrade.submission_id == sub))
            conn.execute(delete(ManualQueueItem).where(ManualQueueItem.submission_id == sub))
            conn.execute(delete(GradingResult).where(GradingResult.submission_id == sub))
            conn.execute(delete(Submission).where(Submission.id == sub))
            conn.execute(delete(Enrollment).where(Enrollment.user_id == student))
            conn.execute(delete(User).where(User.id == student))


def audit_rows(world, action: str):
    """Newest first: (decision, reason_code, args_redacted, result_summary, actor_id, course_id)."""
    from sqlalchemy import text

    with world.owner.connect() as conn:
        return conn.execute(
            text(
                "SELECT decision, reason_code, args_redacted::text, result_summary::text, "
                "actor_id, course_id FROM audit_log WHERE action = :a ORDER BY ts DESC"
            ),
            {"a": action},
        ).all()


class McpHttp:
    """JSON-RPC over the real ASGI app (CapabilityAuth + low-level Server), in process."""

    def __init__(self, client) -> None:
        self.client = client

    def rpc(self, method: str, params=None, token: str | None = None):
        headers = {
            "accept": "application/json, text/event-stream",
            "content-type": "application/json",
            "mcp-protocol-version": PROTOCOL_VERSION,
        }
        if token:
            headers["authorization"] = f"Bearer {token}"
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        return self.client.post("/mcp", headers=headers, json=body)

    def call_tool(self, token: str, name: str, arguments) -> dict:
        """Returns the CallToolResult dict; raises if the HTTP layer refused."""
        resp = self.rpc("tools/call", {"name": name, "arguments": arguments}, token=token)
        resp.raise_for_status()
        return resp.json()["result"]


@contextmanager
def mcp_http() -> Iterator[McpHttp]:
    """Needs DB_ROLE=rubrica_mcp in the environment while requests run."""
    from starlette.testclient import TestClient

    from backend.mcp_server.app import build_app

    with TestClient(build_app(8000), base_url="http://mcp-server:8000") as client:
        yield McpHttp(client)


@asynccontextmanager
async def asgi_transport():
    """An httpx2 transport into the real MCP app, in process, with its lifespan running.
    For agent-side code (backend.agents.common.mcp_tools) driven through the SDK client."""
    import httpx2

    from backend.mcp_server.app import build_app

    app = build_app(8000)
    async with app.router.lifespan_context(app):
        yield httpx2.ASGITransport(app=app)


class _Roles(str):
    """A DB_ROLE value that equals any of several roles (test-only, see services())."""

    roles: frozenset[str]

    def __new__(cls, *roles: str):
        obj = super().__new__(cls, roles[0])
        obj.roles = frozenset(roles)
        return obj

    def __eq__(self, other):
        return other in self.roles

    def __ne__(self, other):
        return other not in self.roles

    __hash__ = str.__hash__


def services(monkeypatch, *roles: str) -> None:
    """Let one test process act as several services (e.g. the grading agent and the MCP
    server in process): session() then accepts each of `roles`. Production keeps one
    DB_ROLE per container."""
    import os
    from importlib import import_module

    session_module = import_module("backend.db.session")  # backend.db.session is also a function

    env = {**os.environ, "DB_ROLE": _Roles(*roles)}
    monkeypatch.setattr(session_module, "environ", env)
