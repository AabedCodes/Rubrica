"""Claude through the Anthropic Messages API (C10; 01-interfaces.md §6).

Translates the provider-neutral messages and ToolSpecs (backend.llm.types) to the Messages API
and back. It is never called directly: get_client() wraps it in GuardedClient, so the pause
check, the minimiser, the budget and the audit row apply to every call exactly as with
FakeLLM (C1).

- The key comes from LLM_API_KEY_FILE (a Docker secret) and is never logged or returned.
- Traffic leaves through HTTPS_PROXY (llm-proxy), whose allow-list holds only the API host.
- The model comes from config (LLM_MODEL, or LLM_MODEL_<ROLE>), never from a model or a user.
- Claude thinks before answering, and thinking counts as output, so each call may use up to
  THINKING_HEADROOM tokens on top of the caller's max_output_tokens. The budget hold covers
  the caller's figure; settle() then records what was actually used (C10).
- A tool-calling turn must be sent back exactly as the model wrote it, thinking included. The
  provider-neutral history keeps only text and tool calls, so this adapter remembers the raw
  blocks of its own replies, keyed by their tool-call IDs, for the rest of the turn.
- Refusals go to the API's default fallback model (server-side fallback). A refusal that
  survives that raises ProviderRefused, which the agent treats like any failed turn.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import anthropic

from backend.llm.errors import LLMError
from backend.llm.types import Completion, Role, ToolCall, ToolSpec

DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "medium"
EFFORTS = frozenset({"low", "medium", "high", "xhigh", "max"})
THINKING_HEADROOM = 8000
FALLBACK_BETA = "server-side-fallback-2026-07-01"
_REMEMBERED_TURNS = 64
_JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


class ProviderRefused(LLMError):
    """The model (and its fallback) declined the request."""

    reason_code = "provider_refused"


class MissingKey(LLMError):
    """LLM_PROVIDER=anthropic but the key file is missing or empty."""

    reason_code = "provider_key_missing"


def _setting(name: str, role: Role, default: str) -> str:
    return os.environ.get(f"{name}_{role.upper()}") or os.environ.get(name) or default


def _read_key() -> str:
    path = Path(os.environ.get("LLM_API_KEY_FILE", "/run/secrets/llm_api_key"))
    try:
        key = path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        key = ""
    if not key or " " in key:  # make secrets leaves the file empty until a key is pasted in
        raise MissingKey("no API key in LLM_API_KEY_FILE")
    return key


class AnthropicLLM:
    """LLMClient for Claude. One instance per agent turn or grading run."""

    def __init__(self, client: Any | None = None) -> None:
        self._client = client or anthropic.Anthropic(api_key=_read_key(), max_retries=2)
        self._raw: dict[tuple[str, ...], list[dict]] = {}

    def complete(
        self,
        *,
        role: Role,
        system: str,
        messages: list[dict],
        tools: list[ToolSpec] | None = None,
        response_schema: dict | None = None,
        max_output_tokens: int,
    ) -> Completion:
        model = _setting("LLM_MODEL", role, DEFAULT_MODEL)
        effort = _setting("LLM_EFFORT", role, DEFAULT_EFFORT)
        output_config: dict[str, Any] = {"effort": effort if effort in EFFORTS else "medium"}
        if response_schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": response_schema}
        request: dict[str, Any] = {
            "model": model,
            "max_tokens": max_output_tokens + THINKING_HEADROOM,
            "system": system,
            "messages": self._to_api(messages),
            "output_config": output_config,
            "betas": [FALLBACK_BETA],
            "fallbacks": "default",
        }
        if role == "chat" and model == "claude-sonnet-5-5" and effort == "low":
            # Start the first tool call promptly while retaining reasoning after tool results.
            request["thinking"] = {"type": "between_tools"}
        if tools:
            request["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.input_schema}
                for t in tools
            ]
        try:
            response = self._client.beta.messages.create(**request)
        except anthropic.BadRequestError:
            if response_schema is None:
                raise
            # Some JSON schemas can't be enforced by the API; ask for JSON in words instead.
            # The caller's validator checks the result either way (C02).
            del output_config["format"]
            request["system"] = f"{system}\n\nReply with one JSON object only, no other text."
            response = self._client.beta.messages.create(**request)
        return self._from_api(response, response_schema is not None)

    def _to_api(self, messages: list[dict]) -> list[dict]:
        """Provider-neutral history to Messages API turns. Consecutive tool results go back
        in one user turn, as the API expects."""
        out: list[dict] = []
        for message in messages:
            role = message.get("role")
            if role == "tool":
                block = {
                    "type": "tool_result",
                    "tool_use_id": message["tool_call_id"],
                    "content": message.get("content") or "",
                }
                last = out[-1] if out else None
                if last and last["role"] == "user" and isinstance(last["content"], list):
                    last["content"].append(block)
                else:
                    out.append({"role": "user", "content": [block]})
            elif role == "assistant":
                calls = message.get("tool_calls") or []
                remembered = self._raw.get(tuple(c.id for c in calls)) if calls else None
                if remembered is not None:
                    out.append({"role": "assistant", "content": remembered})
                    continue
                content: list[dict] = []
                if message.get("content"):
                    content.append({"type": "text", "text": message["content"]})
                content += [
                    {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
                    for c in calls
                ]
                out.append({"role": "assistant", "content": content or ""})
            else:
                out.append({"role": "user", "content": message.get("content") or ""})
        return out

    def _from_api(self, response: Any, structured: bool) -> Completion:
        if response.stop_reason == "refusal":
            raise ProviderRefused("the model declined")
        texts = [b.text for b in response.content if b.type == "text"]
        calls = [
            ToolCall(id=b.id, name=b.name, arguments=b.input if isinstance(b.input, dict) else {})
            for b in response.content
            if b.type == "tool_use"
        ]
        if calls:
            if len(self._raw) >= _REMEMBERED_TURNS:
                self._raw.pop(next(iter(self._raw)))
            self._raw[tuple(c.id for c in calls)] = [
                b.model_dump(mode="json", exclude_none=True) for b in response.content
            ]
        text = "\n\n".join(t for t in texts if t) or None
        parsed = None
        if structured and text:
            found = _JSON_OBJECT.search(text)
            try:
                parsed = json.loads(found.group(0)) if found else None
            except ValueError:
                parsed = None
        usage = response.usage
        read = getattr(usage, "cache_read_input_tokens", 0) or 0
        written = getattr(usage, "cache_creation_input_tokens", 0) or 0
        return Completion(
            text=text,
            tool_calls=calls,
            structured=parsed if isinstance(parsed, dict) else None,
            model_id=response.model,
            input_tokens=usage.input_tokens + read + written,
            output_tokens=usage.output_tokens,
        )
