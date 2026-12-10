"""One conversational turn, shared by the chat and instructor agents (C6, C7; processes 3, 4).

Neither agent keeps anything between turns or has database access: the web app sends the
recent conversation, an assignment list and a 10-minute delegate token.
"""

import json
import logging
import os
from collections.abc import Callable
from dataclasses import asdict
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.agents.common.context import AgentContext
from backend.agents.common.loop import LimitHit, Limits, Tool, run_loop
from backend.agents.common.mcp_tools import (
    TokenControls,
    ToolListChanged,
    TransportFactory,
    load_mcp_tools,
)
from backend.agents.common.prompts import load_prompt
from backend.agents.grading.assembler import wrap
from backend.common import settings
from backend.llm.client import get_client
from backend.llm.errors import BudgetExceeded, Paused
from backend.llm.guards import InMemoryAudit, TokenBudget
from backend.llm.types import Role

log = logging.getLogger(__name__)

UNTRUSTED_SOURCE = {
    "instructor": "course_material",
    "third_party": "third_party_material",
    "blog_post": "blog_post",
    "student_comment": "blog_comment",
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Message(Strict):
    role: Literal["user", "assistant"]
    content: str


class BaseTurn(Strict):
    """Sent by the web app. The token never appears in repr() or messages."""

    user_id: UUID
    course_id: UUID
    token: str = Field(repr=False)
    message: str
    history: list[Message] = []
    token_budget: int = Field(settings.TURN_TOKENS, gt=0)  # held by the web app (C10)


class Search:
    """Wraps every result as untrusted (§9) and remembers its source for the reply."""

    def __init__(self, inner: Tool, sources: list[dict]) -> None:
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


def wrap_feedback(criteria: list[dict], submission_id: str) -> None:
    """Feedback is model-written from a submission, so it goes in as untrusted too."""
    for criterion in criteria:
        if criterion["feedback"]:
            criterion["feedback"] = wrap(
                "submission", submission_id, "ai_feedback", criterion["feedback"]
            )


def run_agent_turn(
    turn: BaseTurn,
    *,
    actor: str,
    role: Role,
    assignments: list[dict],
    tools: frozenset[str],
    guard: Callable[[dict[str, Tool]], dict[str, Tool]],
    limits: Limits,
    transport_factory: TransportFactory | None = None,
    attached: str = "",
) -> dict:
    """{outcome, text, sources, model_calls}. outcome: answered | limit | paused |
    tool_list_changed | error.

    The prompt is prompts/<role>.md. `guard` replaces tools with the agent's wrapped versions.
    `attached` is appended to the user's message: already-wrapped untrusted blocks (C01).
    """
    prompt, version = load_prompt(role)
    ctx = AgentContext(
        actor_id=actor,
        course_id=turn.course_id,
        on_behalf_of=turn.user_id,
        prompt_version=version,
        mcp_url=os.environ.get("MCP_SERVER_URL", "http://mcp-server:8000/mcp"),
        token=turn.token,
    )
    calls = InMemoryAudit()  # no database here: the web app writes these rows to D6
    sources: list[dict] = []
    text = None
    try:
        loaded = load_mcp_tools(ctx, tools, transport_factory=transport_factory)
        result = run_loop(
            client=get_client(
                controls=TokenControls(ctx, transport_factory),
                budget=TokenBudget(turn.token_budget),
                audit=calls,
            ),
            role=role,
            system=f"{prompt}\nAssignments:\n{json.dumps(assignments)}\n",
            messages=[
                *(m.model_dump() for m in turn.history),
                {"role": "user", "content": turn.message + attached},
            ],
            tools={
                **guard(loaded),
                "search_course_material": Search(loaded["search_course_material"], sources),
            },
            limits=limits,
            ctx=ctx,
        )
        text = result.text
        outcome = "answered" if text and text.strip() else "error"
    except (LimitHit, BudgetExceeded):
        outcome = "limit"
    except Paused:
        outcome = "paused"
    except ToolListChanged:
        log.error("%s: the MCP server's tool list is not the reviewed one", actor)
        outcome = "tool_list_changed"
    except Exception:
        log.exception("%s turn failed", actor)
        outcome = "error"
    return {
        "outcome": outcome,
        "text": text if outcome == "answered" else None,
        "sources": sources if outcome == "answered" else [],
        "model_calls": [asdict(r) for r in calls.records],
    }
