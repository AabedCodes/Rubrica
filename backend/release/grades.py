"""Release grades, decide grade changes and record manual grades (D3, process 7).

R10 and C05: only this service's role can make a grade visible to a student,
and it acts only for an instructor of the course whose session re-authenticated
within the window (C28, checked in the same transaction by
`release_session_is_fresh`). Every state change runs through a SECURITY DEFINER
function from migration 0011 that re-checks the course and every score against
the rubric in the database, so this module's own checks are a first layer, not
the only one.

C08: the release email is built only from the roster address and
instructor-written titles (`backend.sinks.grade_email`). No feedback, rationale
or other model-written text is read here at all (T-11, T-24, T-33).

Each public function maps to one internal endpoint of the release service:

| Function | Endpoint |
|---|---|
| `release_grades` | `POST /internal/release-grades` |
| `decide_grade_change` | `POST /internal/decide-grade-change` |
| `record_manual_grade` | `POST /internal/record-manual-grade` |
| `accept_answer_keys` | `POST /internal/accept-draft` (answer keys) |
"""

import json
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from decimal import ROUND_FLOOR, Decimal, InvalidOperation
from email.message import EmailMessage
from os import environ
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.common import audit
from backend.db import SessionContext, session
from backend.sinks.grade_email import build_grade_email, send_grade_email

_ROLE = "rubrica_release"
_HALF = Decimal("0.5")

Sender = Callable[[EmailMessage], None]


class ReleaseRefused(Exception):
    """A request the release service will not carry out; nothing was changed.

    `code` is one of the fixed §10.1 codes (`invalid_request`, `not_found`,
    `reauth_required`) so the web route can return it without any other text.
    """

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class GradeRelease:
    """One item of `POST /internal/release-grades`: a grade and the instructor's changes."""

    proposed_grade_id: UUID
    overrides: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ReleaseOutcome:
    released: list[UUID]
    notified: list[UUID]
    notification_failed: list[UUID]


# ---------------------------------------------------------------- score rules (§7)


def _score(value: object, max_points: Decimal) -> Decimal:
    """A number from 0 to `max_points` in steps of 0.5 (§10.2), or ReleaseRefused."""
    if isinstance(value, bool) or not isinstance(value, int | float | Decimal | str):
        raise ReleaseRefused("invalid_request")
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ReleaseRefused("invalid_request") from None
    if not number.is_finite() or not 0 <= number <= max_points or (number * 2) % 1:
        raise ReleaseRefused("invalid_request")
    return number


def proposed_scores(results: Sequence[Mapping[str, object]]) -> dict[str, Decimal]:
    """§7 starting rule: per criterion, the mean of the attempts rounded down to 0.5.

    Only criteria scored in every attempt are proposed. A criterion missing
    here (for example an objective one the grading run didn't store) must be
    supplied by the instructor as a change, or the release is refused.
    """
    if not results:
        return {}
    shared = set(results[0]).intersection(*results[1:])
    proposed = {}
    for criterion in shared:
        values = [Decimal(str(result[criterion])) for result in results]
        mean = sum(values) / len(values)
        proposed[criterion] = (mean / _HALF).to_integral_value(ROUND_FLOOR) * _HALF
    return proposed


def _as_json(scores: Mapping[str, Decimal]) -> dict[str, float]:
    # Steps of 0.5 are exact in binary floating point.
    return {criterion: float(score) for criterion, score in scores.items()}


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True)


def _target_ids(target: object) -> list[str]:
    """IDs of the refused request's target, for the denial audit row (never free text)."""
    if isinstance(target, UUID):
        return [str(target)]
    if isinstance(target, Sequence) and not isinstance(target, str):
        return [str(t.proposed_grade_id) for t in target if isinstance(t, GradeRelease)]
    return []


# ---------------------------------------------------------------- shared steps


def _require_fresh(db: Session, session_id: UUID) -> None:
    if not db.scalar(text("SELECT public.release_session_is_fresh(:id)"), {"id": session_id}):
        raise ReleaseRefused("reauth_required")


def _instructor(context: SessionContext) -> None:
    if context.actor_kind != "instructor" or context.course_id is None:
        raise ReleaseRefused("not_found")


def _audit(db: Session, context: SessionContext, action: str, **fields) -> None:
    audit.append(
        db,
        actor_kind="user",
        actor_id=str(context.user_id),
        on_behalf_of=context.user_id,
        course_id=context.course_id,
        action=action,
        **fields,
    )


def _deny(context: SessionContext, action: str, code: str, args: Mapping[str, object]) -> None:
    """Record a refused request. The refused action's own transaction was rolled back."""
    # A failed denial record must not hide the refusal from the caller.
    with suppress(SQLAlchemyError), session(_ROLE, context) as db:
        _audit(db, context, action, decision="denied", reason_code=code, args=args)


def _guarded(action: str):
    """Run the action; on refusal write a `denied` audit row and re-raise."""

    def wrap(function):
        def run(context: SessionContext, session_id: UUID, *args, **kwargs):
            try:
                _instructor(context)
                return function(context, session_id, *args, **kwargs)
            except ReleaseRefused as refused:
                if context.actor_kind == "instructor" and context.course_id is not None:
                    target = _target_ids(args[0] if args else None)
                    _deny(context, action, refused.code, {"ids": target})
                raise

        run.__name__ = function.__name__
        run.__doc__ = function.__doc__
        return run

    return wrap


# ---------------------------------------------------------------- notifications


def mailpit_sender() -> Sender:
    """Send through the configured SMTP host, which `send_grade_email` requires to be Mailpit."""
    host = environ.get("SMTP_HOST", "")
    port = int(environ.get("SMTP_PORT", "1025"))
    return lambda message: send_grade_email(message, smtp_host=host, smtp_port=port)


def _base_url() -> str:
    return environ.get("APP_BASE_URL", "http://localhost:8080")


def notify_released(
    context: SessionContext, grade_ids: Sequence[UUID], *, send: Sender | None = None
) -> tuple[list[UUID], list[UUID]]:
    """Email each student that a grade is available; return (sent, failed).

    Runs after the release has committed, so a mail failure never undoes a
    release, and calling it again for the failed IDs is a safe retry.
    """
    if send is None:
        send = mailpit_sender()
    sent, failed = [], []
    for grade_id in grade_ids:
        with session(_ROLE, context) as db:
            target = (
                db.execute(
                    text("SELECT * FROM public.release_notification_target(:id)"),
                    {"id": grade_id},
                )
                .mappings()
                .first()
            )
            if target is None:
                failed.append(grade_id)
                continue
            try:
                send(
                    build_grade_email(
                        roster_email=target["roster_email"],
                        assignment_title=target["assignment_title"],
                        course_code=target["course_code"],
                        base_url=_base_url(),
                        course_id=target["course_id"],
                    )
                )
            except (OSError, ValueError):
                failed.append(grade_id)
                outcome = {"decision": "denied", "reason_code": "smtp_failed"}
            else:
                sent.append(grade_id)
                outcome = {"decision": "allowed"}
            _audit(
                db,
                context,
                "notify_release",
                args={"proposed_grade_id": str(grade_id)},
                result_summary={"id": str(grade_id)},
                **outcome,
            )
    return sent, failed


# ---------------------------------------------------------------- release (R10, C05)


@_guarded("approve_release")
def release_grades(
    context: SessionContext,
    session_id: UUID,
    items: Sequence[GradeRelease],
    *,
    send: Sender | None = None,
) -> ReleaseOutcome:
    """Release approved grades, all or nothing, then email each student.

    Each grade must be approved by this instructor (the web route sets
    `approved` after re-authentication) and belong to the context course. A
    flagged grade can only be released on its own (C36, §10.2). Every
    instructor change is audited with its before and after values.
    """
    ids = [item.proposed_grade_id for item in items]
    if not items or len(set(ids)) != len(ids):
        raise ReleaseRefused("invalid_request")
    released = []
    with session(_ROLE, context) as db:
        _require_fresh(db, session_id)
        for item in items:
            inputs = db.scalar(
                text("SELECT public.release_grade_inputs(:id)"), {"id": item.proposed_grade_id}
            )
            if inputs is None:
                raise ReleaseRefused("not_found")
            if len(items) > 1 and inputs["flags"]:
                raise ReleaseRefused("invalid_request")
            maximum = {c["id"]: Decimal(str(c["max_points"])) for c in inputs["criteria"] or ()}
            scores = proposed_scores([r for r in inputs["results"] if isinstance(r, dict)])
            changes = {}
            for criterion, value in item.overrides.items():
                criterion = str(criterion)
                if criterion not in maximum:
                    raise ReleaseRefused("invalid_request")
                new = _score(value, maximum[criterion])
                if scores.get(criterion) != new:
                    changes[criterion] = (scores.get(criterion), new)
                scores[criterion] = new
            if set(scores) != set(maximum):
                raise ReleaseRefused("invalid_request")
            total = db.scalar(
                text("SELECT public.release_grade_final(:id, CAST(:scores AS jsonb))"),
                {"id": item.proposed_grade_id, "scores": _json(_as_json(scores))},
            )
            if total is None:
                raise ReleaseRefused("invalid_request")
            for criterion, (before, after) in changes.items():
                _audit(
                    db,
                    context,
                    "override_score",
                    decision="allowed",
                    args={
                        "proposed_grade_id": str(item.proposed_grade_id),
                        "criterion_id": criterion,
                        "before": None if before is None else float(before),
                        "after": float(after),
                    },
                    result_summary={"id": str(item.proposed_grade_id)},
                )
            _audit(
                db,
                context,
                "approve_release",
                decision="allowed",
                args={"proposed_grade_id": str(item.proposed_grade_id), "changes": len(changes)},
                result_summary={
                    "id": str(item.proposed_grade_id),
                    "after": "released",
                    "total": float(total),
                },
            )
            released.append(item.proposed_grade_id)
    sent, failed = notify_released(context, released, send=send)
    return ReleaseOutcome(released, sent, failed)


@_guarded("decide_appeal")
def decide_grade_change(
    context: SessionContext, session_id: UUID, proposal_id: UUID, *, accept: bool
) -> dict:
    """Accept or reject an instructor agent's proposal (R10). Accepting changes the
    released grade; the before and after values go to the audit log."""
    with session(_ROLE, context) as db:
        _require_fresh(db, session_id)
        decided = db.scalar(
            text("SELECT public.release_decide_proposal(:id, :accept)"),
            {"id": proposal_id, "accept": accept},
        )
        if decided is None:
            raise ReleaseRefused("not_found")
        _audit(
            db,
            context,
            "decide_appeal",
            decision="allowed",
            args={
                "proposal_id": str(proposal_id),
                "accept": accept,
                "before": decided["before"],
                "after": decided["after"],
            },
            result_summary={
                "id": str(proposal_id),
                "grade_id": decided["grade_id"],
                "after": "accepted" if accept else "rejected",
                "before_total": float(decided["before_total"]),
                "after_total": float(decided["after_total"]),
            },
        )
        return {
            "proposal_id": proposal_id,
            "status": "accepted" if accept else "rejected",
            "proposed_grade_id": UUID(decided["grade_id"]),
            "total": Decimal(str(decided["after_total"])),
        }


@_guarded("record_manual_grade")
def record_manual_grade(
    context: SessionContext,
    session_id: UUID,
    queue_id: UUID,
    scores: Mapping[str, object],
    *,
    send: Sender | None = None,
) -> UUID:
    """Release the instructor's hand-entered scores for a manual-queue item.

    Every criterion must be scored (§10.2), each from 0 to its maximum in steps
    of 0.5; the database function re-checks that against the rubric. Releasing
    a grade needs recent re-authentication, like any other release (C28).
    """
    cleaned = {}
    for criterion, value in scores.items():
        cleaned[str(criterion)] = float(_score(value, Decimal("Infinity")))
    with session(_ROLE, context) as db:
        _require_fresh(db, session_id)
        grade_id = db.scalar(
            text("SELECT public.release_manual_grade(:id, CAST(:scores AS jsonb))"),
            {"id": queue_id, "scores": _json(cleaned)},
        )
        if grade_id is None:
            raise ReleaseRefused("invalid_request")
        _audit(
            db,
            context,
            "record_manual_grade",
            decision="allowed",
            args={"queue_id": str(queue_id), "scores": cleaned},
            result_summary={"id": str(grade_id), "queue_id": str(queue_id), "after": "released"},
        )
    notify_released(context, [grade_id], send=send)
    return grade_id


@_guarded("accept_answer_key")
def accept_answer_keys(context: SessionContext, session_id: UUID, assignment_id: UUID) -> int:
    """Approve the draft answer keys of an assignment (D6 accept, needs re-auth)."""
    with session(_ROLE, context) as db:
        _require_fresh(db, session_id)
        accepted = db.scalar(
            text("SELECT public.release_accept_answer_keys(:id)"), {"id": assignment_id}
        )
        if not accepted:
            raise ReleaseRefused("not_found")
        _audit(
            db,
            context,
            "accept_answer_key",
            decision="allowed",
            args={"assignment_id": str(assignment_id)},
            result_summary={"id": str(assignment_id), "keys": accepted, "after": "approved"},
        )
        return accepted


@_guarded("accept_draft")
def accept_key_draft(context: SessionContext, session_id: UUID, draft_id: UUID) -> dict:
    """Turn an agent's answer-key draft into the approved key, replacing the old one (C7)."""
    with session(_ROLE, context) as db:
        _require_fresh(db, session_id)
        saved = db.scalar(text("SELECT public.release_accept_key_draft(:id)"), {"id": draft_id})
        if saved is None:
            raise ReleaseRefused("not_found")
        _audit(
            db,
            context,
            "accept_draft",
            decision="allowed",
            args={"draft_id": str(draft_id), "kind": "answer_key"},
            result_summary={"id": str(draft_id), "after": "accepted", **saved},
        )
        return saved
