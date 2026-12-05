"""Atomic, re-authenticated grade release (D3, C05, C28)."""

import json
from collections.abc import Mapping, Sequence
from decimal import Decimal
from uuid import UUID

from sqlalchemy import text

from backend.common import audit
from backend.db import SessionContext, session
from backend.release.publication import require_fresh_session

Score = int | float | Decimal

_GRADE_INPUTS = text("SELECT * FROM public.release_grade_inputs(:grade_ids, :session_id)")
_RELEASE = text("""
    SELECT public.release_approved_grade(:grade_id, :session_id, CAST(:scores AS jsonb))
""")


def _score(value: Score, maximum: Score) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ValueError("Scores must be numbers")
    score = Decimal(str(value))
    if not score.is_finite() or not 0 <= score <= Decimal(str(maximum)) or score % Decimal("0.5"):
        raise ValueError("Score must be within the rubric limit in steps of 0.5")
    return score


def _proposed_scores(row) -> dict[str, float]:
    attempts = row.attempts or []
    if (
        not row.rubric
        or [attempt["attempt"] for attempt in attempts] != [1, 2]
        or attempts[0]["run_id"] != attempts[1]["run_id"]
        or any((attempt["scores"] or {}).keys() != row.rubric.keys() for attempt in attempts)
    ):
        raise ValueError("Grade requires two complete accepted attempts from the same run")
    first, second = (attempt["scores"] for attempt in attempts)
    # Half-point inputs let integer division round the mean down to a half point.
    return {
        criterion: float(
            (_score(first[criterion], maximum) + _score(second[criterion], maximum)) // 1 / 2
        )
        for criterion, maximum in row.rubric.items()
    }


def release_grades(
    context: SessionContext,
    session_id: UUID,
    grade_ids: Sequence[UUID],
    score_changes: Mapping[UUID, Mapping[UUID, Score]] | None = None,
) -> int:
    """Release a batch approved by this instructor and return the number newly released.

    Exact retries of released grades are harmless. Every row is locked and validated before
    commit, so an invalid item rolls back the whole batch, including its audit record.
    """
    ids = set(grade_ids)
    changes = score_changes or {}
    if not ids or len(ids) != len(grade_ids) or changes.keys() - ids:
        raise ValueError("A release needs distinct grades and changes limited to those grades")

    with session("rubrica_release", context) as db:
        require_fresh_session(db, session_id)
        rows = db.execute(_GRADE_INPUTS, {"grade_ids": sorted(ids), "session_id": session_id}).all()
        if len(rows) != len(ids):
            raise PermissionError("One or more grades are unavailable for release")

        released = {}
        for row in rows:
            overrides = {str(key): score for key, score in changes.get(row.grade_id, {}).items()}
            if overrides.keys() - (row.rubric or {}).keys():
                raise ValueError("Score changes must use criteria from the grade's rubric")
            before = _proposed_scores(row)
            after = before | {
                key: float(_score(value, row.rubric[key])) for key, value in overrides.items()
            }
            if row.grade_status == "released":
                if row.final_scores != after:
                    raise ValueError("An already released grade cannot be changed by approval")
                continue
            if not db.scalar(
                _RELEASE,
                {"grade_id": row.grade_id, "session_id": session_id, "scores": json.dumps(after)},
            ):
                raise PermissionError("Grade is unavailable for release")
            released[str(row.grade_id)] = {"before": before, "after": after}

        if released:
            audit.append(
                db,
                actor_kind="user",
                actor_id=str(context.user_id),
                course_id=context.course_id,
                action="approve_release",
                decision="allowed",
                args={"proposed_grade_ids": list(released), "scores": released},
                result_summary={"released": len(released)},
            )
        return len(released)
