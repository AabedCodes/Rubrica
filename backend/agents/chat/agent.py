"""Student chat agent, process 3 (C6; C21, C22, C33; T-01, T-05, T-35).

run_turn() answers one message; the web app then checks the reply against the answer keys
and stores it.

What code decides, not the model:
- which tools exist here (TOOLS); the MCP server checks the token's scopes again;
- an appeal's reason must be the student's own words, so injected course text can't write an
  appeal that the instructor reads as the student's (T-02, T-03);
- the sources shown under a reply come from the search results.
"""

from uuid import UUID

from backend.agents.common.context import AgentContext
from backend.agents.common.key_overlap import words
from backend.agents.common.loop import Limits
from backend.agents.common.mcp_tools import TransportFactory
from backend.agents.common.turn import BaseTurn, Strict, run_agent_turn, wrap_feedback

ACTOR = "chat-agent"
TOOLS = frozenset({"search_course_material", "get_my_feedback", "open_appeal"})
LIMITS = Limits(max_steps=6, max_seconds=60.0, max_output_tokens=800)  # starting values
MIN_REASON_WORDS = 3


class AssignmentRef(Strict):
    assignment_id: UUID
    title: str
    submission_id: UUID | None


class Turn(BaseTurn):
    assignments: list[AssignmentRef] = []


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
    )
