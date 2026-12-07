"""Instructor agent, process 4 (C7; C05, C22, C25; T-02, T-35).

It reads appeals that students wrote, so assume it can be fooled. What limits the damage:
- its tools only save drafts and pending proposals; none releases, publishes or accepts;
- it has no database role and no service_auth_release secret, so it can't call process 7;
- the confirmation screen shows stored values, not this agent's description of them;
- it never sees a chat transcript, a student's name or an answer key.
"""

from uuid import UUID

from backend.agents.common.context import AgentContext
from backend.agents.common.loop import Limits
from backend.agents.common.mcp_tools import TransportFactory
from backend.agents.common.turn import BaseTurn, Strict, run_agent_turn, wrap_feedback
from backend.agents.grading.assembler import wrap
from backend.identity.tokens import SCOPES

ACTOR = "instructor-agent"
TOOLS = SCOPES["instructor_delegate"]
LIMITS = Limits(max_steps=12, max_seconds=60.0, max_output_tokens=3000)  # starting values


class AssignmentRef(Strict):
    assignment_id: UUID
    title: str
    status: str


class Turn(BaseTurn):
    assignments: list[AssignmentRef] = []


class _Appeals:
    """The student's reason and the AI feedback go in as untrusted text (§9)."""

    def __init__(self, inner) -> None:
        self.spec = inner.spec
        self._inner = inner

    def run(self, arguments: dict, ctx: AgentContext) -> dict:
        body = self._inner.run(arguments, ctx)
        for appeal in body.get("appeals", []):
            appeal["reason_text"] = wrap(
                "appeal", appeal["appeal_id"], "student", appeal["reason_text"]
            )
            wrap_feedback(appeal["criteria"], appeal["submission_id"])
        return body


def run_turn(turn: Turn, *, transport_factory: TransportFactory | None = None) -> dict:
    return run_agent_turn(
        turn,
        actor=ACTOR,
        role="instructor",
        assignments=[a.model_dump(mode="json") for a in turn.assignments],
        tools=TOOLS,
        guard=lambda tools: {**tools, "list_appeals": _Appeals(tools["list_appeals"])},
        limits=LIMITS,
        transport_factory=transport_factory,
    )
