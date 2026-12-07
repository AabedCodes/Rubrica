"""Drive the instructor agent end to end in one process (C7): web route -> instructor agent ->
MCP server -> PostgreSQL, and web route -> release service. Synthetic data only."""

from __future__ import annotations

import io
import json
from contextlib import contextmanager
from urllib.error import HTTPError
from uuid import UUID, uuid4

from fastapi.encoders import jsonable_encoder
from sqlalchemy import delete, insert, select, update
from starlette.testclient import TestClient

from backend.agents.instructor.agent import Turn, run_turn
from backend.app import agent_turns, internal
from backend.db.models import Appeal, GradeChangeProposal, ProposedGrade
from backend.identity import tokens
from backend.llm import fake
from backend.mcp_server import tools
from backend.release import service
from tests.support import mcp
from tests.support.api_clients import make_client
from tests.support.chat import VECTOR, ScriptedModel

WEB_KEY, RELEASE_KEY = "CANARY-T19-c7a1", "CANARY-T19-c7b2"


def ask_release(service: TestClient, url: str, body: dict, key: str) -> dict:
    """What internal._post does, against the release service in this process."""
    path = url.removeprefix("http://release:8000")
    reply = service.post(path, json=body, headers={"X-Service-Auth": key})
    if reply.status_code >= 400:
        raise HTTPError(url, reply.status_code, "", None, io.BytesIO(reply.content))
    return reply.json()


class InstructorAgent:
    def __init__(self, world, monkeypatch, name: str = "instructor1") -> None:
        self.world = world
        self._patch = monkeypatch
        monkeypatch.setattr(tokens, "_pepper", lambda: b"CANARY-T19-c7c3")
        monkeypatch.setattr(tools, "_embedder", lambda: lambda _text: VECTOR)
        monkeypatch.setattr(agent_turns, "memory", agent_turns.Memory())
        secrets = {"service_auth_web": WEB_KEY, "service_auth_release": RELEASE_KEY}
        monkeypatch.setattr(internal, "_secret", secrets.__getitem__)
        monkeypatch.setattr(internal, "_post", self._post)
        mcp.services(monkeypatch, "rubrica_web", "rubrica_mcp", "rubrica_release")
        self.release = TestClient(service.create_app(RELEASE_KEY.encode()))
        self.client = make_client(world, name)
        self.model = ScriptedModel()
        self.conversation: str | None = None

    def _post(self, url: str, body: dict, secret: str, _timeout: int) -> dict:
        if url == "http://instructor-agent:8000/turn":
            turn = Turn.model_validate(json.loads(json.dumps(body)))
            return jsonable_encoder(run_turn(turn, transport_factory=mcp.asgi_transport))
        return ask_release(self.release, url, body, internal._secret(secret))

    def say(self, message: str, *steps, course: str = "course1"):
        self.model = ScriptedModel(*steps)
        self._patch.setattr(fake, "_installed", self.model)
        body = {"message": message, "conversation_id": self.conversation}
        reply = self.client.post(f"/courses/{self.world.ids[course]}/instructor-agent", body)
        if reply.status == 200:
            self.conversation = reply.json["conversation_id"]
        return reply


def final_grade(world) -> tuple[dict, float]:
    where = ProposedGrade.id == world.ids["g_alice_a1_released"]
    with world.owner.connect() as conn:
        row = conn.execute(
            select(ProposedGrade.final_scores, ProposedGrade.final_total).where(where)
        ).one()
    return row.final_scores, float(row.final_total)


@contextmanager
def appealed_grade(world, reason: str):
    """Alice's released a1 grade (2 of 4) with one open appeal. Yields the appeal ID."""
    ids, appeal = world.ids, uuid4()
    grade = ProposedGrade.id == ids["g_alice_a1_released"]
    with world.owner.begin() as conn:
        conn.execute(
            update(ProposedGrade)
            .where(grade)
            .values(final_scores={str(ids["criterion_a1"]): 2}, final_total=2)
        )
        conn.execute(
            insert(Appeal).values(
                id=appeal,
                submission_id=ids["s_alice_a1"],
                student_id=ids["alice"],
                reason_text=reason,
            )
        )
    try:
        yield appeal
    finally:
        with world.owner.begin() as conn:
            conn.execute(delete(GradeChangeProposal))
            conn.execute(delete(Appeal))
            conn.execute(
                update(ProposedGrade).where(grade).values(final_scores=None, final_total=None)
            )


def proposal(world, appeal: UUID, score: float, rationale: str = "Synthetic rationale."):
    """A propose_grade_change step for ScriptedModel."""
    scores = [{"criterion_id": str(world.ids["criterion_a1"]), "score": score}]
    return (
        "propose_grade_change",
        {"appeal_id": str(appeal), "scores": scores, "rationale": rationale},
    )
