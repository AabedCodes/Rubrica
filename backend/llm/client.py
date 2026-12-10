"""The only way to call a model (01-interfaces.md §6, C1).

get_client() builds the provider client named by LLM_PROVIDER and always returns it
wrapped in GuardedClient, so every call in the system passes the same checks:

1. role is known; grader and checker never receive tools (C18, C26)
2. the course is not paused (C30)
3. no roster identifier in the prompt (C12, T-22)
4. the budget can hold max_output_tokens (C10)
5. one audit record per call, allowed or denied, with hashes and counts only (§8)
"""

import hashlib
import json
import os
from dataclasses import asdict, dataclass, is_dataclass
from typing import Any
from uuid import UUID

from backend.llm.errors import LLMError, ProgrammingError, UnknownProvider
from backend.llm.guards import (
    Audit,
    Budget,
    Controls,
    InMemoryControls,
    LogAudit,
    ModelCallRecord,
    TokenBudget,
)
from backend.llm.minimiser import Minimiser, empty_roster
from backend.llm.types import ROLES, Completion, LLMClient, Role, ToolSpec

NO_TOOL_ROLES: frozenset[str] = frozenset({"grader", "checker"})


@dataclass(frozen=True)
class CallContext:
    """Who is calling and for whom. Comes from the service and its token, never from a model.

    Not part of the provider-side LLMClient protocol in §6; only GuardedClient takes it.
    """

    actor_id: str  # agent service name, e.g. "grading-agent"
    course_id: UUID | None = None
    on_behalf_of: UUID | None = None  # user ID or run ID from the token
    prompt_version: str | None = None  # SHA-256 of the prompt file (C9, SO7)


def _plain(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    raise TypeError(f"not JSON serialisable: {type(value).__name__}")


def sha256_of(
    system: str,
    messages: list[dict],
    tools: list[ToolSpec] | None = None,
    response_schema: dict | None = None,
) -> str:
    """Hash of everything sent to the model, for the audit record instead of the text."""
    canonical = json.dumps(
        {"system": system, "messages": messages, "tools": tools, "schema": response_schema},
        default=_plain,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class GuardedClient:
    """Wraps a provider client. Every model call in the system goes through here."""

    def __init__(
        self,
        inner: LLMClient,
        *,
        controls: Controls,
        budget: Budget,
        audit: Audit,
        minimiser: Minimiser,
    ) -> None:
        self._inner = inner
        self._controls = controls
        self._budget = budget
        self._audit = audit
        self._minimiser = minimiser

    def complete(
        self,
        *,
        role: Role,
        system: str,
        messages: list[dict],
        tools: list[ToolSpec] | None = None,
        response_schema: dict | None = None,
        max_output_tokens: int,
        ctx: CallContext,
    ) -> Completion:
        input_sha = sha256_of(system, messages, tools, response_schema)
        try:
            if role not in ROLES:
                raise ProgrammingError("unknown model role")
            if role in NO_TOOL_ROLES and tools:
                raise ProgrammingError(f"{role} must never receive tools")  # C18, C26
            if max_output_tokens <= 0:
                raise ProgrammingError("max_output_tokens must be positive")
            self._controls.raise_if_paused(ctx.course_id)  # C30
            self._minimiser.assert_clean(system, messages)  # C12, T-22
            reserved = self._budget.reserve(ctx.course_id, role, max_output_tokens)  # C10
        except LLMError as err:
            self._record(ctx, role, input_sha, None, 0, 0, "denied", err.reason_code)
            raise

        try:
            out = self._inner.complete(
                role=role,
                system=system,
                messages=messages,
                tools=tools,
                response_schema=response_schema,
                max_output_tokens=max_output_tokens,
            )
        except Exception:
            self._budget.settle(ctx.course_id, reserved, 0, 0)
            self._record(ctx, role, input_sha, None, 0, 0, "allowed", "provider_error")
            raise

        self._budget.settle(ctx.course_id, reserved, out.input_tokens, out.output_tokens)
        self._record(
            ctx, role, input_sha, out.model_id, out.input_tokens, out.output_tokens, "allowed"
        )
        return out

    def _record(
        self,
        ctx: CallContext,
        role: str,
        input_sha: str,
        model_id: str | None,
        input_tokens: int,
        output_tokens: int,
        decision: str,
        reason_code: str | None = None,
    ) -> None:
        self._audit.model_call(
            ModelCallRecord(
                actor_id=ctx.actor_id,
                on_behalf_of=ctx.on_behalf_of,
                course_id=ctx.course_id,
                role=role,
                model_id=model_id,
                prompt_version=ctx.prompt_version,
                input_sha256=input_sha,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                decision=decision,
                reason_code=reason_code,
            )
        )


def get_client(
    *,
    controls: Controls | None = None,
    budget: Budget | None = None,
    audit: Audit | None = None,
    minimiser: Minimiser | None = None,
) -> GuardedClient:
    """Build the client for LLM_PROVIDER ("fake", the default, or "anthropic"), always wrapped
    in GuardedClient.

    Hooks not passed in fall back to the stand-ins in backend.llm.guards. The agents pass their
    own pause checks and audit; E9 adds the real budget.
    """
    provider = os.environ.get("LLM_PROVIDER", "fake").strip().lower()
    inner: LLMClient
    if provider == "anthropic":
        from backend.llm.providers.anthropic import AnthropicLLM

        inner = AnthropicLLM()
    elif provider == "fake":
        from backend.llm import fake

        inner = fake.installed() or fake.FakeLLM(os.environ.get("LLM_FAKE_SCRIPT", "default"))
    else:
        raise UnknownProvider("no adapter for this LLM_PROVIDER (C10)")
    return GuardedClient(
        inner,
        controls=controls or InMemoryControls(),
        budget=budget or TokenBudget(),
        audit=audit or LogAudit(),
        minimiser=minimiser or Minimiser(empty_roster),
    )
