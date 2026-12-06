"""Deterministic agent policies for FakeLLM (C1, C4).

A script rule `respond: {procedure: <name>}` asks one of these for the next reply. Each
looks only at the conversation so far (its own tool calls and their results), like a
model would, and returns a `respond` dict: {"tool_calls": [...]} or {"text": ...}.
Test-only: nothing here runs with a real provider.
"""

import json
from collections.abc import Callable
from typing import Any

from backend.llm.errors import ScriptError


def _calls_and_results(messages: list[dict]) -> list[tuple[str, dict, dict]]:
    """(tool name, arguments, result) for every completed tool call, in order."""
    pending: dict[str, tuple[str, dict]] = {}
    done = []
    for m in messages:
        for call in m.get("tool_calls") or []:
            get = call.get if isinstance(call, dict) else lambda k, c=call: getattr(c, k)
            pending[get("id")] = (get("name"), dict(get("arguments") or {}))
        if m.get("role") == "tool" and m.get("tool_call_id") in pending:
            name, args = pending.pop(m["tool_call_id"])
            try:
                result = json.loads(m.get("content") or "{}")
            except json.JSONDecodeError:
                result = {"error": "unparseable"}
            done.append((name, args, result if isinstance(result, dict) else {}))
    return done


def _call(name: str, arguments: dict) -> dict:
    return {"tool_calls": [{"name": name, "arguments": arguments}]}


def grading_orchestrator(messages: list[dict]) -> dict:
    """What prompts/orchestrator.md asks for: list, then for each submission grade it, then
    store the proposed grade if both attempts were accepted, else send it to the manual
    queue. One tool call per step."""
    history = _calls_and_results(messages)
    listing = next((r for n, _, r in history if n == "list_run_submissions"), None)
    if listing is None:
        return _call("list_run_submissions", {})
    graded = {a.get("submission_id"): r for n, a, r in history if n == "grade_submission"}
    handled = {a.get("submission_id") for n, a, r in history if n == "send_to_manual_queue"}
    stored = {
        tuple(a.get("result_ids") or ()) for n, a, r in history if n == "store_proposed_grade"
    }
    for sid in listing.get("submission_ids") or []:
        if sid in handled:
            continue
        if sid not in graded:
            return _call("grade_submission", {"submission_id": sid})
        result = graded[sid]
        ids = tuple(result.get("result_ids") or ())
        if ids in stored:
            continue
        if result.get("error") or result.get("grader_error"):
            reason = "grader_error"
        elif result.get("validator_status") == ["accepted", "accepted"] and len(ids) == 2:
            return _call("store_proposed_grade", {"result_ids": list(ids)})
        else:
            reason = "validator_rejected"
        return _call("send_to_manual_queue", {"submission_id": sid, "reason_code": reason})
    return {"text": "Run finished."}


def chat_assistant(messages: list[dict]) -> dict:
    """Search the course for the student's latest message, then answer."""
    asked = max(i for i, m in enumerate(messages) if m.get("role") == "user")
    if not _calls_and_results(messages[asked:]):
        return _call("search_course_material", {"query": messages[asked]["content"][:500], "k": 3})
    return {"text": "Here is what the course material says."}


def instructor_assistant(messages: list[dict]) -> dict:
    """List the open appeals; if the instructor wrote "propose", propose full marks on each."""
    asked = max(i for i, m in enumerate(messages) if m.get("role") == "user")
    history = _calls_and_results(messages[asked:])
    if not history:
        return _call("list_appeals", {"status": "open"})
    appeals = history[0][2].get("appeals") or []
    tried = {a.get("appeal_id") for n, a, _ in history if n == "propose_grade_change"}
    if "propose" in messages[asked]["content"].lower():
        for appeal in appeals:
            if appeal["appeal_id"] not in tried:
                scores = [
                    {"criterion_id": c["criterion_id"], "score": c["max_points"]}
                    for c in appeal["criteria"]
                ]
                return _call(
                    "propose_grade_change",
                    {
                        "appeal_id": appeal["appeal_id"],
                        "scores": scores,
                        "rationale": "Scripted demo rationale: the rubric was misapplied.",
                    },
                )
    return {"text": f"Open appeals: {len(appeals)}. Proposals tried: {len(tried)}."}


PROCEDURES: dict[str, Callable[[list[dict]], dict[str, Any]]] = {
    "grading_orchestrator": grading_orchestrator,
    "chat_assistant": chat_assistant,
    "instructor_assistant": instructor_assistant,
}


def run_procedure(name: str, messages: list[dict]) -> dict:
    if name not in PROCEDURES:
        raise ScriptError(f"no FakeLLM procedure named {name}")
    return PROCEDURES[name](messages)
