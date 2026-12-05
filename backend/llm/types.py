"""Provider-neutral model types (01-interfaces.md §6, C1).

Messages are plain dicts:

    {"role": "user", "content": "text"}
    {"role": "assistant", "content": "text or None", "tool_calls": [ToolCall, ...]}
    {"role": "tool", "tool_call_id": "abc", "content": "json string"}
"""

from dataclasses import dataclass, field
from typing import Literal, Protocol, get_args

Role = Literal["orchestrator", "grader", "checker", "chat", "instructor"]
ROLES: frozenset[str] = frozenset(get_args(Role))


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class Completion:
    text: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    structured: dict | None = None  # parsed JSON when response_schema was given
    model_id: str = ""
    input_tokens: int = 0
    output_tokens: int = 0


class LLMClient(Protocol):
    """What every provider adapter (and FakeLLM) implements. Callers never use it directly:
    they get a GuardedClient from backend.llm.client.get_client()."""

    def complete(
        self,
        *,
        role: Role,
        system: str,
        messages: list[dict],
        tools: list[ToolSpec] | None = None,
        response_schema: dict | None = None,
        max_output_tokens: int,
    ) -> Completion: ...
