"""Drive the student chat end to end in one process (C6): web route -> chat agent -> MCP
server -> PostgreSQL, with a scripted model. Synthetic data only."""

from __future__ import annotations

import json
from contextlib import contextmanager
from uuid import uuid4

from fastapi.encoders import jsonable_encoder
from sqlalchemy import insert, select

from backend.agents.chat.agent import Turn, run_turn
from backend.app import agent_turns, chat_files, internal
from backend.db.models import ChatTranscript, Material, MaterialChunk
from backend.identity import tokens
from backend.llm import fake
from backend.llm.types import Completion, ToolCall
from backend.mcp_server import tools
from tests.support import mcp
from tests.support.api_clients import make_client

VECTOR = [1.0] + [0.0] * 383


class ScriptedModel:
    """Plays `steps` in order: a string is a final reply, (tool, arguments) is a tool call.
    Keeps everything the model was sent."""

    def __init__(self, *steps) -> None:
        self.steps = list(steps)
        self.seen: list[dict] = []

    def complete(self, *, system, messages, tools=None, **_kwargs) -> Completion:
        self.seen.append(
            {
                "system": system,
                "messages": json.loads(json.dumps(messages, default=vars)),
                "tools": sorted(t.name for t in tools or []),
            }
        )
        step = self.steps.pop(0)
        if isinstance(step, str):
            return Completion(text=step, model_id="scripted")
        return Completion(text=None, tool_calls=[ToolCall(uuid4().hex, *step)], model_id="scripted")

    def tool_results(self) -> list[dict]:
        last = self.seen[-1]["messages"]
        return [json.loads(m["content"]) for m in last if m["role"] == "tool"]


class Chat:
    def __init__(self, world, monkeypatch, student: str = "alice") -> None:
        self.world = world
        self._patch = monkeypatch
        monkeypatch.setattr(tokens, "_pepper", lambda: b"CANARY-T19-c6a7")
        monkeypatch.setattr(tools, "_embedder", lambda: lambda _text: VECTOR)
        monkeypatch.setattr(internal, "ask_agent", self._ask)
        monkeypatch.setattr(agent_turns, "memory", agent_turns.Memory())
        monkeypatch.setattr(chat_files, "store", chat_files.Store())
        mcp.services(monkeypatch, "rubrica_web", "rubrica_mcp")
        self.client = make_client(world, student)
        self.model = ScriptedModel()
        self.conversation: str | None = None

    @staticmethod
    def _ask(_service: str, turn: dict) -> dict:
        body = Turn.model_validate(json.loads(json.dumps(turn)))
        return jsonable_encoder(run_turn(body, transport_factory=mcp.asgi_transport))

    def say(self, message: str, *steps, course: str = "course1", attachments=()):
        """Send one message; the model plays `steps`."""
        self.model = ScriptedModel(*steps)
        self._patch.setattr(fake, "_installed", self.model)
        body = {"message": message, "conversation_id": self.conversation}
        if attachments:
            body["attachment_ids"] = list(attachments)
        reply = self.client.post(f"/courses/{self.world.ids[course]}/chat", body)
        if reply.status == 200:
            self.conversation = reply.json["conversation_id"]
        return reply

    def attach(self, name: str, kind: str, content: bytes, course: str = "course1"):
        form = {"file": (name, kind, content)}
        return self.client.post(f"/courses/{self.world.ids[course]}/chat/attachments", form=form)

    def transcripts(self) -> list[list[dict]]:
        with self.world.owner.connect() as conn:
            query = select(ChatTranscript.messages).order_by(ChatTranscript.created_at)
            return list(conn.scalars(query))


@contextmanager
def published_material(world, text: str, kind: str = "third_party"):
    """A published course 1 chunk that every search returns."""
    material = uuid4()
    with world.owner.begin() as conn:
        conn.execute(
            insert(Material.__table__).values(
                id=material,
                course_id=world.ids["course1"],
                title="Synthetic chapter",
                source_kind=kind,
                uploader_id=world.ids["instructor1"],
                sha256="test",
                status="published",
            )
        )
        conn.execute(
            insert(MaterialChunk.__table__).values(
                id=uuid4(),
                material_id=material,
                course_id=world.ids["course1"],
                visibility="published",
                source_label="Synthetic chapter",
                text=text,
                embedding=VECTOR,
            )
        )
    try:
        yield material
    finally:
        with world.owner.begin() as conn:
            conn.execute(
                MaterialChunk.__table__.delete().where(MaterialChunk.material_id == material)
            )
            conn.execute(Material.__table__.delete().where(Material.id == material))
