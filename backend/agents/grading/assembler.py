"""Context assembler, process 2.2 (C01, C18; 01-interfaces.md §7, §9).

Code, not a model, decides what the quarantined grader reads, in a fixed order:
instructions (system prompt), then the rubric and approved answer keys labelled as
instructor material, then the course excerpts and the submission, each wrapped as
untrusted content. Students are identified by submission ID only (C12): no name, email
or user ID.

Course search happens here, not in the orchestrator (C35). The query is built from the
assignment title and the open criteria's labels, never from the submission, so a student
can't steer which excerpts the grader sees. search_for_grading returns published course
materials of this course only (C24, RLS).

Labelling is a mitigation, not a boundary: C18 (no tools), C02 (validator) and C05
(instructor approval) bound what a fooled grader can do.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from backend.agents.common.prompts import load_prompt
from backend.retrieval.search import Chunk

EXCERPTS = 6  # k for search_for_grading; starting value
MAX_QUERY_CHARS = 500  # search_for_grading's own limit

_CLOSE = re.compile(r"</\s*untrusted", re.IGNORECASE)
SOURCES = frozenset(
    {
        "submission",
        "course_material",
        "third_party_material",
        "blog_post",
        "blog_comment",
        "web_page",
        "appeal",
        "student_attachment",
        "student_message",
    }
)


def wrap(source: str, id_: str, trust: str, text: str) -> str:
    """§9: wrap content we didn't write; the text can't close the block early."""
    if source not in SOURCES:
        raise ValueError("unknown untrusted source")
    safe = _CLOSE.sub("&lt;/untrusted", text)
    return f'<untrusted source="{source}" id="{id_}" trust="{trust}">\n{safe}\n</untrusted>'


@dataclass(frozen=True)
class Criterion:
    id: UUID
    label: str
    max_points: Decimal


@dataclass(frozen=True)
class GraderPrompt:
    system: str
    messages: list[dict]
    response_schema: dict
    prompt_version: str


def response_schema(criteria: list[Criterion]) -> dict:
    """§7 output format. Per-criterion maximums are in the schema (FakeLLM placeholders and
    provider-side structured output both read them); the validator re-checks everything."""
    ids = [str(c.id) for c in criteria]

    def per_criterion(value_schema: dict) -> dict:
        return {
            "type": "object",
            "additionalProperties": False,
            "properties": dict.fromkeys(ids, value_schema),
        }

    scores = per_criterion({"type": "number"})
    scores["properties"] = {
        str(c.id): {"type": "number", "minimum": 0, "maximum": float(c.max_points)}
        for c in criteria
    }
    scores["required"] = ids
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["scores", "feedback", "quotes"],
        "properties": {
            "scores": scores,
            "feedback": per_criterion({"type": "string", "maxLength": 1000}),
            "quotes": per_criterion({"type": "array", "items": {"type": "string"}}),
        },
    }


def search_query(assignment_title: str, criteria: list[Criterion]) -> str:
    """C35: from the assignment and rubric only. Nothing the student wrote goes in."""
    labels = "; ".join(c.label for c in criteria)
    return f"{assignment_title}. {labels}".strip()[:MAX_QUERY_CHARS]


def _excerpt(chunk: Chunk) -> str:
    source = "third_party_material" if chunk.trust == "third_party" else "course_material"
    return wrap(source, str(chunk.id), chunk.trust, chunk.text)


def grader_prompt(
    *,
    assignment_title: str,
    criteria: list[Criterion],
    answer_keys: dict[UUID, str],
    submission_id: UUID,
    submission_text: str,
    excerpts: Sequence[Chunk] = (),
) -> GraderPrompt:
    system, version = load_prompt("grader")
    rubric = "\n".join(
        f"- criterion {c.id}: {c.label} (maximum {c.max_points} points)\n"
        f"  answer key: {answer_keys.get(c.id, '(none)')}"
        for c in criteria
    )
    instructor = (
        f"<instructor_material>\nAssignment: {assignment_title}\nRubric:\n{rubric}\n"
        "</instructor_material>"
    )
    parts = [instructor]
    if excerpts:
        parts.append("Course excerpts:\n" + "\n".join(_excerpt(c) for c in excerpts))
    parts.append(wrap("submission", str(submission_id), "student", submission_text))
    return GraderPrompt(
        system=system,
        messages=[{"role": "user", "content": "\n\n".join(parts)}],
        response_schema=response_schema(criteria),
        prompt_version=version,
    )
