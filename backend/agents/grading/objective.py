"""Objective criteria marked by code, never by a model (C20; 01-interfaces.md §7).

`submissions.objective_answers[criterion_id]` is compared with `answer_keys.expected`:

- `{"type": "choice", "value": "B"}`: case-insensitive exact match after trimming;
- `{"type": "numeric", "value": 3.5, "tolerance": 0.01}`: |answer - value| <= tolerance.

A missing or unparseable answer scores 0. A criterion with no usable key can't be
marked fairly, so `mark` reports it and grade_submission sends the submission to the
manual queue instead of guessing.
"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from uuid import UUID


@dataclass(frozen=True)
class ObjectiveCriterion:
    id: UUID
    max_points: Decimal


@dataclass(frozen=True)
class Marks:
    scores: dict[str, Decimal]  # criterion ID -> 0 or max_points
    unmarkable: frozenset[str]  # criterion IDs with no usable approved key


def _number(value) -> Decimal | None:
    if isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def _correct(expected: dict, answer) -> bool | None:
    """True or False, or None when the key itself is unusable."""
    kind = expected.get("type")
    if kind == "choice":
        value = expected.get("value")
        if not isinstance(value, str) or not value.strip():
            return None
        return isinstance(answer, str) and answer.strip().casefold() == value.strip().casefold()
    if kind == "numeric":
        value, tolerance = _number(expected.get("value")), _number(expected.get("tolerance", 0))
        if value is None or tolerance is None or tolerance < 0:
            return None
        given = _number(answer) if answer is not None else None
        return given is not None and abs(given - value) <= tolerance
    return None


def mark(
    criteria: list[ObjectiveCriterion],
    expected: dict[UUID, dict | None],
    answers: dict | None,
) -> Marks:
    answers = answers if isinstance(answers, dict) else {}
    scores: dict[str, Decimal] = {}
    unmarkable: set[str] = set()
    for c in criteria:
        key = expected.get(c.id)
        result = _correct(key, answers.get(str(c.id))) if isinstance(key, dict) else None
        if result is None:
            unmarkable.add(str(c.id))
            continue
        scores[str(c.id)] = c.max_points if result else Decimal(0)
    return Marks(scores=scores, unmarkable=frozenset(unmarkable))
