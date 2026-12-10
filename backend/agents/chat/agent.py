"""Student chat agent, process 3 (C6; C21, C22, C33; T-01, T-05, T-35).

run_turn() answers one message; the web app then checks the reply against the answer keys
and stores it.

What code decides, not the model:
- which tools exist here (TOOLS); the MCP server checks the token's scopes again;
- an appeal's reason must be the student's own words, so injected course text can't write an
  appeal that the instructor reads as the student's (T-02, T-03);
- the sources shown under a reply come from the search results.
"""

from typing import Annotated
from uuid import UUID

from pydantic import Field

from backend.agents.common.context import AgentContext
from backend.agents.common.key_overlap import words
from backend.agents.common.loop import Limits
from backend.agents.common.mcp_tools import TransportFactory
from backend.agents.common.turn import BaseTurn, Strict, run_agent_turn, wrap_feedback
from backend.agents.grading.assembler import wrap

ACTOR = "chat-agent"
TOOLS = frozenset({"search_course_material", "get_my_feedback", "open_appeal"})
# Long, tutor-style answers (C6): up to ~3,000 words. The web app waits AGENT_TIMEOUT (150 s).
LIMITS = Limits(max_steps=6, max_seconds=120.0, max_output_tokens=4000)
MIN_REASON_WORDS = 3


class AssignmentRef(Strict):
    assignment_id: UUID
    title: str
    submission_id: UUID | None


class Attachment(Strict):
    """A file the student attached, as text. The web app read it (chat_files)."""

    name: Annotated[str, Field(min_length=1, max_length=120)]
    text: Annotated[str, Field(max_length=30_000)]


class Turn(BaseTurn):
    assignments: list[AssignmentRef] = []
    attachments: Annotated[list[Attachment], Field(max_length=3)] = []


def attached_blocks(attachments: list[Attachment]) -> str:
    """Each file as an untrusted block (C01, T-03). The name is the student's too, so it goes
    inside the block, never into the tag."""
    return "".join(
        "\n\n" + wrap("student_attachment", str(n), "student", f"File: {a.name}\n\n{a.text}")
        for n, a in enumerate(attachments, 1)
    )


class _Feedback:
    def __init__(self, inner) -> None:
        self.spec = inner.spec
        self._inner = inner

    def run(self, arguments: dict, ctx: AgentContext) -> dict:
        body = self._inner.run(arguments, ctx)
        if "error" not in body:
            wrap_feedback(body["criteria"], body["submission_id"])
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
    said = [m.content for m in turn.history if m.role == "user"] + [turn.message]
    return run_agent_turn(
        turn,
        actor=ACTOR,
        role="chat",
        assignments=[a.model_dump(mode="json") for a in turn.assignments],
        tools=TOOLS,
        guard=lambda tools: {
            "get_my_feedback": _Feedback(tools["get_my_feedback"]),
            "open_appeal": _Appeal(tools["open_appeal"], said),
        },
        limits=LIMITS,
        transport_factory=transport_factory,
        attached=attached_blocks(turn.attachments),
    )
