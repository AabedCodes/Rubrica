"""What an agent knows about the job it is doing (C3; C21, C32).

Identity comes from the job (and its capability token), never from a model. The raw token
lives only here: it is not part of repr(), never put in messages, and only McpTool reads it
to fill the Authorization header (TB-8).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from backend.llm.client import CallContext


def _no_step(step: int, messages: list[dict], out: Any) -> None:
    return None


@dataclass(frozen=True)
class AgentContext:
    actor_id: str  # "grading-agent", "chat-agent", "instructor-agent"
    course_id: UUID
    on_behalf_of: UUID | None  # user ID (delegates) or run ID (grading)
    prompt_version: str  # SHA-256 of the system prompt file (C9, SO7)
    mcp_url: str = "http://mcp-server:8000/mcp"
    token: str = field(default="", repr=False, compare=False)
    on_step: Callable[[int, list[dict], Any], None] = field(
        default=_no_step, repr=False, compare=False
    )
    extra: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    def call_context(self, prompt_version: str | None = None) -> CallContext:
        """The model-call context for GuardedClient (C1): who is calling, for whom."""
        return CallContext(
            actor_id=self.actor_id,
            course_id=self.course_id,
            on_behalf_of=self.on_behalf_of,
            prompt_version=prompt_version or self.prompt_version,
        )
