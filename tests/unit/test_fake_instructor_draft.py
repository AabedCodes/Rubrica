"""FakeLLM's instructor_assistant drafts an assignment on request (C7, C25, C01)."""

import json

from backend.llm.fake_procedures import instructor_assistant

MARKER = "CANARY-T03-9b4e"  # retrieved text must not reach the draft


def _tool_turn(call_id: str, name: str, arguments: dict, result: dict) -> list[dict]:
    return [
        {
            "role": "assistant",
            "tool_calls": [{"id": call_id, "name": name, "arguments": arguments}],
        },
        {"role": "tool", "tool_call_id": call_id, "content": json.dumps(result)},
    ]


def test_draft_request_searches_then_drafts_from_source_labels_only():
    messages = [{"role": "user", "content": "Draft an assignment on indirect prompt injection."}]
    step = instructor_assistant(messages)
    assert step["tool_calls"][0]["name"] == "search_course_material"

    found = {
        "results": [
            {"text": f"Slide text. {MARKER}", "label": "W4L1 · Indirect injection"},
            {"text": "More slide text.", "source_label": "W3L1 · Direct jailbreaks"},
        ]
    }
    messages += _tool_turn("1", "search_course_material", step["tool_calls"][0]["arguments"], found)
    step = instructor_assistant(messages)
    call = step["tool_calls"][0]
    assert call["name"] == "draft_assignment"
    draft = call["arguments"]
    assert draft["title"] == "Assignment · Indirect prompt injection"
    assert "“W4L1 · Indirect injection” and “W3L1 · Direct jailbreaks”" in draft["instructions"]
    assert MARKER not in json.dumps(draft)
    assert sum(c["max_points"] for c in draft["criteria"]) == 10

    messages += _tool_turn("2", "draft_assignment", draft, {"draft_id": "d1"})
    reply = instructor_assistant(messages)["text"]
    assert "AI drafts page" in reply and "until you accept it" in reply


def test_other_requests_still_list_appeals():
    step = instructor_assistant([{"role": "user", "content": "Any open appeals?"}])
    assert step["tool_calls"][0]["name"] == "list_appeals"
