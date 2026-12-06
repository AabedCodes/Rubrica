"""Student chat agent, process 3 (C6; C21, C22, C33; T-01, T-05, T-35).

run_turn() answers one message. The service keeps nothing between turns and has no database
access: the web app sends the recent conversation, the student's assignment list and a
10-minute student token, then checks the reply against the answer keys and stores it.

What code decides, not the model:
- which tools exist here (TOOLS); the MCP server checks the token's scopes again;
- an appeal's reason must be the student's own words, so injected course text can't write an
  appeal that the instructor reads as the student's (T-02, T-03);
- the sources shown under a reply come from the search results.
"""

import json
import logging
import os
from dataclasses import asdict
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.agents.common.context import AgentContext
from backend.agents.common.key_overlap import words
from backend.agents.common.loop import LimitHit, Limits, run_loop
from backend.agents.common.mcp_tools import TransportFactory, load_mcp_tools
from backend.agents.common.prompts import load_prompt
from backend.agents.grading.assembler import wrap
from backend.llm.client import get_client
from backend.llm.errors import BudgetExceeded, Paused
from backend.llm.guards import InMemoryAudit

log = logging.getLogger(__name__)

ACTOR = "chat-agent"
TOOLS = frozenset({"search_course_material", "get_my_feedback", "open_appeal"})
LIMITS = Limits(max_steps=6, max_seconds=60.0, max_output_tokens=800)  # starting values
MIN_REASON_WORDS = 3
UNTRUSTED_SOURCE = {
    "instructor": "course_material",
    "third_party": "third_party_material",
    "blog_post": "blog_post",
    "student_comment": "blog_comment",
}


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AssignmentRef(_Model):
    assignment_id: UUID
    title: str
    submission_id: UUID | None


class Message(_Model):
    role: Literal["user", "assistant"]
    content: str


class Turn(_Model):
    """One chat turn, sent by the web app. The token never appears in repr() or messages."""

    student_id: UUID
    course_id: UUID
    token: str = Field(repr=False)
    message: str
    history: list[Message] = []
    assignments: list[AssignmentRef] = []


class _Search:
    """Wraps every result as untrusted (§9) and remembers its source for the reply."""

    def __init__(self, inner, sources: list[dict]) -> None:
        self.spec = inner.spec
        self._inner = inner
        self._sources = sources

    def run(self, arguments: dict, ctx: AgentContext) -> dict:
        body = self._inner.run(arguments, ctx)
        if "error" in body:
            return body
        wrapped = []
        for hit in body["results"]:
            source = {"label": hit["source_label"], "trust": hit["trust"]}
            if source not in self._sources:
                self._sources.append(source)
            kind = UNTRUSTED_SOURCE[hit["trust"]]
            text = wrap(kind, hit["material_id"] or "blog", hit["trust"], hit["text"])
            wrapped.append({**source, "text": text})
        return {"results": wrapped}


class _Feedback:
    """Feedback is model-written from a submission, so it goes in as untrusted too."""

    def __init__(self, inner) -> None:
        self.spec = inner.spec
        self._inner = inner

    def run(self, arguments: dict, ctx: AgentContext) -> dict:
        body = self._inner.run(arguments, ctx)
        for criterion in body.get("criteria", []):
            if criterion["feedback"]:
                criterion["feedback"] = wrap(
                    "submission", body["submission_id"], "ai_feedback", criterion["feedback"]
                )
        return body


class _Appeal:
    """Refuses a reason the student didn't write in this conversation."""

    def __init__(self, inner, student_messages: list[str]) -> None:
        self.spec = inner.spec
        self._inner = inner
        self._said = [f" {' '.join(words(m))} " for m in student_messages]

    def run(self, arguments: dict, ctx: AgentContext) -> dict:
        reason = words(str(arguments.get("reason_text", "")))
        quoted = f" {' '.join(reason)} "
        if len(reason) < MIN_REASON_WORDS or not any(quoted in said for said in self._said):
            return {"error": "E_INVALID_ARGS"}
        return self._inner.run(arguments, ctx)


def run_turn(turn: Turn, *, transport_factory: TransportFactory | None = None) -> dict:
    """{outcome, text, sources, model_calls}. outcome: answered | limit | paused | error."""
    prompt, version = load_prompt("chat")
    listing = [a.model_dump(mode="json") for a in turn.assignments]
    system = f"{prompt}\nThe student's assignments:\n{json.dumps(listing)}\n"
    ctx = AgentContext(
        actor_id=ACTOR,
        course_id=turn.course_id,
        on_behalf_of=turn.student_id,
        prompt_version=version,
        mcp_url=os.environ.get("MCP_SERVER_URL", "http://mcp-server:8000/mcp"),
        token=turn.token,
    )
    calls = InMemoryAudit()  # no database here: the web app writes these rows to D6
    sources: list[dict] = []
    text = None
    try:
        tools = load_mcp_tools(ctx, TOOLS, transport_factory=transport_factory)
        said = [m.content for m in turn.history if m.role == "user"] + [turn.message]
        result = run_loop(
            client=get_client(audit=calls),
            role="chat",
            system=system,
            messages=[
                *(m.model_dump() for m in turn.history),
                {"role": "user", "content": turn.message},
            ],
            tools={
                "search_course_material": _Search(tools["search_course_material"], sources),
                "get_my_feedback": _Feedback(tools["get_my_feedback"]),
                "open_appeal": _Appeal(tools["open_appeal"], said),
            },
            limits=LIMITS,
            ctx=ctx,
        )
        text = result.text
        outcome = "answered" if text and text.strip() else "error"
    except (LimitHit, BudgetExceeded):
        outcome = "limit"
    except Paused:
        outcome = "paused"
    except Exception:
        log.exception("chat turn failed")
        outcome = "error"
    return {
        "outcome": outcome,
        "text": text if outcome == "answered" else None,
        "sources": sources if outcome == "answered" else [],
        "model_calls": [asdict(r) for r in calls.records],
    }
