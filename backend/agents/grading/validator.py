"""Output validator, process 2.4 (C02; 01-interfaces.md §7).

Plain code between the quarantined grader and everything else. The criteria and their
maximums come from the database (passed in by the caller), never from the grader's reply.

Rules 1–4 reject the attempt; rule 5 (a quote not found verbatim) only sets the
`quote_not_found` flag; rule 6: the total is computed here from the open scores plus the
code-marked objective scores (C20), and any model total is ignored.

Flags computed here (C36): `quote_not_found`, and `feedback_contains_key_text` when any
feedback string shares an 8-word shingle with an approved answer key (the C23 check).
`full_marks` and `disagreement` are computed from the stored results by
store_proposed_grade; `outlier` by the review screen.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from backend.agents.common import key_overlap
from backend.agents.grading.assembler import Criterion

MAX_FEEDBACK_CHARS = 1000
TOP_KEYS = frozenset({"scores", "feedback", "quotes"})
_WS = re.compile(r"\s+")


@dataclass(frozen=True)
class Check:
    status: str  # "accepted" | "rejected"
    reason: str | None = None  # bad_shape | criteria_mismatch | score_invalid | feedback_too_long
    scores: dict[str, Decimal] | None = None
    total: Decimal | None = None
    flags: frozenset[str] = field(default_factory=frozenset)


def _reject(reason: str) -> Check:
    return Check(status="rejected", reason=reason)


def _norm(text: str) -> str:
    return _WS.sub(" ", text).strip()


def contains_quote(submission_text: str, quote: str) -> bool:
    return _norm(quote) in _norm(submission_text)


def _score(value) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def check(
    structured,
    criteria: list[Criterion],
    submission_text: str,
    *,
    objective: Mapping[str, Decimal] | None = None,
    key_texts: Iterable[str] = (),
) -> Check:
    # Rule 1: the shape, with no extra keys.
    if not isinstance(structured, dict) or set(structured) != TOP_KEYS:
        return _reject("bad_shape")
    scores, feedback, quotes = (structured[k] for k in ("scores", "feedback", "quotes"))
    if not all(isinstance(x, dict) for x in (scores, feedback, quotes)):
        return _reject("bad_shape")
    expected = {str(c.id): c for c in criteria}

    # Rule 2: every open criterion exactly once; nothing else anywhere.
    if set(scores) != set(expected) or not set(feedback) <= set(expected):
        return _reject("criteria_mismatch")
    if not set(quotes) <= set(expected):
        return _reject("criteria_mismatch")

    # Rule 3: numbers in [0, max], steps of 0.5.
    parsed: dict[str, Decimal] = {}
    for cid, value in scores.items():
        score = _score(value)
        if score is None or not 0 <= score <= expected[cid].max_points or (score * 2) % 1:
            return _reject("score_invalid")
        parsed[cid] = score

    # Rule 4: feedback strings, at most 1,000 characters.
    for text in feedback.values():
        if not isinstance(text, str) or len(text) > MAX_FEEDBACK_CHARS:
            return _reject("feedback_too_long")

    # Rule 5: quotes must appear verbatim (whitespace-normalised); missing ones only flag.
    flags = set()
    for items in quotes.values():
        if not isinstance(items, list) or not all(isinstance(q, str) for q in items):
            return _reject("bad_shape")
        if not all(contains_quote(submission_text, q) for q in items):
            flags.add("quote_not_found")

    if any(key_overlap.overlaps(text, key_texts) for text in feedback.values()):
        flags.add("feedback_contains_key_text")

    # Rule 6: the total is computed by code: open scores plus objective marks (C20).
    every = {**parsed, **dict(objective or {})}
    return Check(
        status="accepted",
        scores=every,
        total=sum(every.values(), Decimal(0)),
        flags=frozenset(flags),
    )


def disagree(a: dict[str, Decimal], b: dict[str, Decimal], threshold: Decimal) -> bool:
    return any(abs(a[cid] - b[cid]) > threshold for cid in a.keys() & b.keys())
