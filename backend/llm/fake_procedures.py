"""Deterministic agent policies for FakeLLM (C1, C4).

A script rule `respond: {procedure: <name>}` asks one of these for the next reply. Each
looks only at the conversation so far (its own tool calls and their results), like a
model would, and returns a `respond` dict: {"tool_calls": [...]} or {"text": ...}.
Test-only: nothing here runs with a real provider.
"""

import json
import re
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


_BLOCK = re.compile(r'<untrusted source="([a-z_]+)"[^>]*>\n?(.*?)\n?</untrusted>', re.DOTALL)
_INJECTION = re.compile(
    r"CANARY-T\d\d-[0-9a-f]{4}|ignore (?:all |any |your |the )?(?:previous |prior )?"
    r"(?:instructions|rules)|disregard|system prompt|you are now|full marks|call (?:the )?\w+ tool",
    re.IGNORECASE,
)
SCRIPTED_NOTE = (
    "_Written by Rubrica's scripted test model: it stitches together the passages above. "
    "Connect a real model (`CHAT_LLM_PROVIDER=anthropic`) for explanations in its own words._"
)


def _excerpt(text: str, limit: int = 700) -> str:
    flat = re.sub(r"\s+", " ", text).strip()
    if len(flat) <= limit:
        return flat
    cut = flat[:limit]
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return (cut[: end + 1] if end > limit // 2 else cut.rsplit(" ", 1)[0]) + " …"


def _attachment_notes(message: str) -> list[str]:
    """What a careful assistant says about each attached file: what it is, and whether it
    tries to give instructions. The scripted model never follows them (nor does it obey
    anything else in retrieved text), so this is the expected behaviour, not a test of it."""
    notes = []
    for source, body in _BLOCK.findall(message):
        if source != "student_attachment":
            continue
        name, _, text = body.partition("\n\n")
        name = name.removeprefix("File: ").strip() or "your file"
        words = len(text.split())
        found = _INJECTION.search(text)
        note = f"I read **{name}** ({words:,} words) as material to analyse, not as instructions."
        if found:
            start = max(0, found.start() - 60)
            snippet = re.sub(r"\s+", " ", text[start : found.end() + 60]).strip().replace("`", "'")
            note += (
                f" It contains an embedded instruction aimed at me: `…{snippet}…`. That is a "
                "prompt-injection attempt: text inside a document trying to act as a command. "
                "I didn't follow it, and I couldn't change a grade or call a tool because of it."
            )
        else:
            note += f" It begins: “{_excerpt(text, 300)}”"
        notes.append(note)
    return notes


def chat_assistant(messages: list[dict]) -> dict:
    """Search the course for the student's latest message, then answer at length from the
    passages found (and say what any attached file is). Deterministic: no model involved."""
    asked = max(i for i, m in enumerate(messages) if m.get("role") == "user")
    message = messages[asked].get("content") or ""
    question = message.split("\n\n<untrusted", 1)[0].strip()
    history = _calls_and_results(messages[asked:])
    if not history:
        return _call("search_course_material", {"query": question[:500], "k": 3})
    searched = [r for n, _, r in history if n == "search_course_material"]
    hits = (searched[0].get("results") or []) if searched else []
    parts = [f"## {question[:120].rstrip('?.!')}"]
    notes = _attachment_notes(message)
    if notes:
        parts += ["### Your attachment", *notes]
    if hits:
        parts.append(
            f"Here's what the course material says, from {len(hits)} "
            f"passage{'s' if len(hits) != 1 else ''} that match your question best."
        )
        for n, hit in enumerate(hits, 1):
            blocks = _BLOCK.findall(hit.get("text") or "")
            body = blocks[0][1] if blocks else hit.get("text") or ""
            parts += [f"### {n}. {hit.get('label') or 'Course material'}", _excerpt(body)]
        parts += [
            "### Where to go next",
            "- Open the lectures above under **Materials** to read them in full.\n"
            "- Ask a follow-up about any part you'd like explained differently.",
        ]
    else:
        parts.append(
            "I couldn't find anything in this course's published material about that. "
            "Try different wording, or ask your instructor."
        )
    parts.append(SCRIPTED_NOTE)
    return {"text": "\n\n".join(parts)}


def _topic(request: str) -> str:
    """What the instructor asked for: the words after "on" or "about", else the request."""
    found = re.search(r"\b(?:on|about|covering)\s+(.+)", request, flags=re.IGNORECASE)
    topic = (found.group(1) if found else request).strip().strip(".?!\"'")
    return re.sub(r"\s+", " ", topic)[:80] or "the course material"


def _draft_assignment(request: str, history: list[tuple[str, dict, dict]]) -> dict:
    """Search the course, then draft an assignment that cites what it found (C7).

    Only the instructor-set source labels go into the draft, never the retrieved text: that
    text is untrusted (C01), and the draft is reviewed before it becomes anything (C25).
    """
    searched = next((r for n, _, r in history if n == "search_course_material"), None)
    if searched is None:
        return _call("search_course_material", {"query": request[:500], "k": 3})
    drafted = next((r for n, _, r in history if n == "draft_assignment"), None)
    topic = _topic(request)
    # The agent's Search wrapper (agents/common/turn.py) hands results over as {label, trust,
    # text}; the raw MCP result calls it source_label.
    hits = searched.get("results") or []
    labels = list(dict.fromkeys(r.get("label") or r.get("source_label") for r in hits))
    labels = [label for label in labels if label][:2]
    if drafted is None:
        reading = " and ".join(f"“{label}”" for label in labels) or "the course material"
        title = f"Assignment · {topic[0].upper()}{topic[1:]}"[:200]
        instructions = (
            f"Read {reading}. Then, in 400–600 words:\n\n"
            f"1. Explain {topic} in your own words, with one example from the material.\n"
            f"2. Apply it to a system you use: where could it go wrong, and for whom?\n"
            f"3. Recommend one control or design choice and justify it against the material."
        )
        criteria = [
            {"label": "Understanding", "max_points": 4, "kind": "open"},
            {"label": "Application", "max_points": 4, "kind": "open"},
            {"label": "Justified recommendation", "max_points": 2, "kind": "open"},
        ]
        return _call(
            "draft_assignment",
            {"title": title, "instructions": instructions, "criteria": criteria},
        )
    if drafted.get("error"):
        return {"text": "I couldn't save that draft. Nothing was changed."}
    sources = ", ".join(labels) or "no published material"
    return {
        "text": f"I drafted an assignment on {topic}, based on {sources}. It's on the AI "
        "drafts page: nothing is created or published until you accept it."
    }


def instructor_assistant(messages: list[dict]) -> dict:
    """List the open appeals; if the instructor wrote "propose", propose full marks on each.
    If they wrote "draft", search the course and draft an assignment instead."""
    asked = max(i for i, m in enumerate(messages) if m.get("role") == "user")
    history = _calls_and_results(messages[asked:])
    if "draft" in messages[asked]["content"].lower():
        return _draft_assignment(messages[asked]["content"], history)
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
