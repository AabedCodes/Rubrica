"""The Claude adapter (C10) without a network: a stand-in client records each request and
answers with real SDK response objects. The key is a synthetic CANARY-T19 fixture."""

import pytest
from anthropic.types.beta import BetaMessage

from backend.llm.client import get_client
from backend.llm.providers import anthropic as adapter
from backend.llm.types import ToolCall, ToolSpec

SEARCH = ToolSpec("search_course_material", "Search the course.", {"type": "object"})
USAGE = {"input_tokens": 120, "output_tokens": 40, "cache_read_input_tokens": 30}


def message(content: list[dict], stop: str = "end_turn") -> BetaMessage:
    return BetaMessage.model_validate(
        {
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-5",
            "content": content,
            "stop_reason": stop,
            "stop_sequence": None,
            "usage": USAGE,
        }
    )


class Recorder:
    def __init__(self, *replies: BetaMessage) -> None:
        self.replies = list(replies)
        self.requests: list[dict] = []
        self.beta = self
        self.messages = self

    def create(self, **request):
        self.requests.append(request)
        return self.replies.pop(0)


def test_a_tool_turn_is_replayed_exactly_with_its_thinking_and_results_are_grouped():
    thinking = {"type": "thinking", "thinking": "", "signature": "sig-synthetic"}
    calls = [
        {"type": "tool_use", "id": "t1", "name": "search_course_material", "input": {"q": "a"}},
        {"type": "tool_use", "id": "t2", "name": "search_course_material", "input": {"q": "b"}},
    ]
    client = Recorder(
        message([thinking, *calls], "tool_use"), message([{"type": "text", "text": "Done."}])
    )
    llm = adapter.AnthropicLLM(client)
    first = llm.complete(
        role="chat",
        system="s",
        messages=[{"role": "user", "content": "Explain"}],
        tools=[SEARCH],
        max_output_tokens=4000,
    )
    assert [c.id for c in first.tool_calls] == ["t1", "t2"]
    assert first.input_tokens == 150 and first.output_tokens == 40
    history = [
        {"role": "user", "content": "Explain"},
        {"role": "assistant", "content": None, "tool_calls": first.tool_calls},
        {"role": "tool", "tool_call_id": "t1", "content": '{"results": []}'},
        {"role": "tool", "tool_call_id": "t2", "content": '{"results": []}'},
    ]
    second = llm.complete(role="chat", system="s", messages=history, max_output_tokens=4000)
    assert second.text == "Done." and second.model_id == "claude-opus-5-5"
    sent = client.requests[1]["messages"]
    assert sent[1]["role"] == "assistant"
    assert sent[1]["content"][0] == thinking  # replayed unchanged (preserved thinking)
    assert [b["id"] for b in sent[1]["content"][1:]] == ["t1", "t2"]
    assert sent[2] == {
        "role": "user",
        "content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": '{"results": []}'},
            {"type": "tool_result", "tool_use_id": "t2", "content": '{"results": []}'},
        ],
    }


def test_request_uses_configured_model_effort_fallback_and_thinking_headroom(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "claude-opus-5-5")
    monkeypatch.setenv("LLM_EFFORT_CHAT", "low")
    monkeypatch.setenv("LLM_EFFORT", "not-a-level")
    client = Recorder(message([{"type": "text", "text": "Hi"}]))
    adapter.AnthropicLLM(client).complete(
        role="chat", system="s", messages=[{"role": "user", "content": "Hi"}], max_output_tokens=10
    )
    request = client.requests[0]
    assert request["model"] == "claude-opus-5-5"
    assert request["max_tokens"] == 10 + adapter.THINKING_HEADROOM
    assert request["output_config"] == {"effort": "low"}
    assert request["fallbacks"] == "default" and request["betas"] == [adapter.FALLBACK_BETA]
    assert "tools" not in request
    assert "thinking" not in request


def test_low_effort_sonnet_chat_thinks_between_tools(monkeypatch):
    monkeypatch.setenv("LLM_MODEL_CHAT", "claude-sonnet-5-5")
    monkeypatch.setenv("LLM_EFFORT_CHAT", "low")
    client = Recorder(message([{"type": "text", "text": "Hi"}]))
    adapter.AnthropicLLM(client).complete(
        role="chat", system="s", messages=[{"role": "user", "content": "Hi"}], max_output_tokens=10
    )
    assert client.requests[0]["thinking"] == {"type": "between_tools"}


def test_a_history_built_elsewhere_still_converts():
    client = Recorder(message([{"type": "text", "text": "ok"}]))
    call = ToolCall("x1", "search_course_material", {"q": "a"})
    history = [
        {"role": "user", "content": "q"},
        {"role": "assistant", "content": "Looking.", "tool_calls": [call]},
        {"role": "tool", "tool_call_id": "x1", "content": "{}"},
    ]
    adapter.AnthropicLLM(client).complete(
        role="chat", system="s", messages=history, max_output_tokens=10
    )
    assert client.requests[0]["messages"][1]["content"] == [
        {"type": "text", "text": "Looking."},
        {"type": "tool_use", "id": "x1", "name": "search_course_material", "input": {"q": "a"}},
    ]


def test_structured_output_is_parsed_and_a_refusal_raises():
    client = Recorder(
        message([{"type": "text", "text": '{"score": 3}'}]),
        message([], "refusal"),
    )
    llm = adapter.AnthropicLLM(client)
    schema = {"type": "object", "properties": {"score": {"type": "number"}}}
    out = llm.complete(
        role="grader",
        system="s",
        messages=[{"role": "user", "content": "grade"}],
        response_schema=schema,
        max_output_tokens=500,
    )
    assert out.structured == {"score": 3}
    assert client.requests[0]["output_config"]["format"] == {
        "type": "json_schema",
        "schema": schema,
    }
    with pytest.raises(adapter.ProviderRefused):
        llm.complete(
            role="chat",
            system="s",
            messages=[{"role": "user", "content": "x"}],
            max_output_tokens=10,
        )


def test_get_client_needs_a_key_file_for_anthropic(monkeypatch, tmp_path):
    key = tmp_path / "llm_api_key"
    key.write_text("")
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_API_KEY_FILE", str(key))
    with pytest.raises(adapter.MissingKey):
        get_client()
    key.write_text("CANARY-T19-a11c-synthetic-key\n")
    assert get_client() is not None  # builds the SDK client; nothing is sent
