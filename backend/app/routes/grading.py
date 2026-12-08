"""Start grading runs, review their results and approve grades (C5, D3; 01-interfaces.md §7,
§10.2; R10, C05, C28, C29, C30, C36; T-04, T-31). Instructors of the course only.
"""

from datetime import timedelta
from statistics import fmean, pstdev
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt
from sqlalchemy import text

from backend.agents.grading.validator import contains_quote
from backend.app import agent_turns, internal
from backend.app.errors import ApiError
from backend.app.grade_approval import MAX_BATCH, approve_grades
from backend.app.records import expected_text, grading_member
from backend.app.security import ROLE, Member, SignedIn, require_reauth
from backend.common import audit
from backend.db.session import SessionContext, session
from backend.identity import tokens
from backend.identity.sessions import CurrentUser
from backend.release.grades import ReleaseOutcome, ReleaseRefused, proposed_scores

router = APIRouter()

RUN_TTL = timedelta(minutes=35)  # config.MAX_RUN_SECONDS plus 5 minutes; see STALE in 0015
FLAGS = (
    "full_marks",
    "disagreement",
    "quote_not_found",
    "citation_not_supported",
    "feedback_contains_key_text",
)


def _hand_over(member: Member, run_id: UUID, assignment_id: UUID) -> None:
    """Mint the run token and give it to the grading agent. If that fails, end the run."""
    system = SessionContext("system", course_id=member.course_id)
    with session(ROLE, system) as db:
        token = tokens.mint(
            db,
            "grading_run",
            course_id=member.course_id,
            run_id=run_id,
            assignment_id=assignment_id,
            ttl=RUN_TTL,
        )
    try:
        internal.start_run(run_id, member.course_id, assignment_id, token)
    except ApiError:
        with session(ROLE, system) as db:
            tokens.revoke_for(db, run_id=run_id)
        with session(ROLE, member.context()) as db:
            db.execute(text("SELECT public.end_grading_run(:id, 'failed')"), {"id": run_id})
        raise


@router.post("/assignments/{assignment_id}/grading-runs", status_code=201)
def start_run(assignment_id: UUID, user: SignedIn) -> dict[str, Any]:
    member = grading_member(user, "assignment", assignment_id)
    with session(ROLE, member.context()) as db:
        paused = agent_turns.paused(db, member.course_id)
        db.execute(text("SELECT public.queue_unreadable_files(:id)"), {"id": assignment_id})
        started = db.scalar(
            text("SELECT public.start_grading_run(:id, :paused)"),
            {"id": assignment_id, "paused": paused},
        )
        if started is None:  # still a draft, or a run is already active
            raise ApiError("invalid_request")
        run_id, count = UUID(started["run_id"]), started["submissions"]
        audit.append(
            db,
            actor_kind="user",
            actor_id=str(user.id),
            on_behalf_of=user.id,
            course_id=member.course_id,
            action="start_grading_run",
            decision="allowed",
            args={"assignment_id": assignment_id, "paused": paused},
            result_summary={"run_id": run_id, "submissions": count},
        )
    if paused:
        return {"run_id": run_id, "submissions": 0, "sent_to_manual_queue": count}
    if count:
        _hand_over(member, run_id, assignment_id)
    return {"run_id": run_id, "submissions": count}


# ---------------------------------------------------------------- review


def _scores(grade: dict) -> dict[str, float]:
    """The final scores once released, otherwise the §7 proposal from the two attempts."""
    if grade["final_scores"] is not None:
        return grade["final_scores"]
    attempts = [r["scores"] for r in grade["results"] if isinstance(r["scores"], dict)]
    return {k: float(v) for k, v in proposed_scores(attempts).items()}


def review_rows(db, assignment_id: UUID) -> list[dict[str, Any]]:
    """The review list. `flags` includes `outlier`, which approve() needs for C36."""
    grades = db.scalar(text("SELECT public.assignment_grades(:id)"), {"id": assignment_id})
    totals = {g["id"]: sum(_scores(g).values()) for g in grades}
    counted = [totals[g["id"]] for g in grades if g["status"] != "rejected"]
    mean, spread = (fmean(counted), pstdev(counted)) if counted else (0, 0)
    rows = []
    for g in grades:
        flags = [name for name in FLAGS if g["flags"].get(name) is True]
        if spread and abs(totals[g["id"]] - mean) > 2 * spread:
            flags.append("outlier")
        rows.append(
            {
                "id": g["id"],
                "submission_id": g["submission_id"],
                "student": g["student"],
                "total": totals[g["id"]],
                "max_total": g["max_total"],
                "status": g["status"],
                "flags": flags,
            }
        )
    return rows


def _criterion(c: dict, grade: dict) -> dict[str, Any]:
    key = c["id"]
    first = grade["results"][0] if grade["results"] else {}
    attempts = [(r["scores"] or {}).get(key) for r in grade["results"]]
    attempts += [None] * (2 - len(attempts))  # manual grades have no attempts
    # Both attempts' quotes: either one can have set quote_not_found.
    quotes = dict.fromkeys(q for r in grade["results"] for q in (r["quotes"] or {}).get(key) or [])
    objective = None
    if c["kind"] == "objective":
        objective = {
            "answer": c["answer"],
            "expected": expected_text(c["expected"]),
            "mark": attempts[0],
        }
    return {
        "criterion_id": key,
        "label": c["label"],
        "kind": c["kind"],
        "max_points": c["max_points"],
        "attempt1": attempts[0],
        "attempt2": attempts[1],
        "proposed": _scores(grade).get(key),
        "feedback": (first.get("feedback") or {}).get(key),
        "quotes": [{"text": q, "found": contains_quote(grade["text"], q)} for q in quotes],
        "objective": objective,
    }


@router.get("/assignments/{assignment_id}/proposed-grades")
def proposed_grades(assignment_id: UUID, user: SignedIn) -> list[dict[str, Any]]:
    member = grading_member(user, "assignment", assignment_id)
    with session(ROLE, member.context()) as db:
        return review_rows(db, assignment_id)


@router.get("/proposed-grades/{grade_id}")
def proposed_grade(grade_id: UUID, user: SignedIn) -> dict[str, Any]:
    member = grading_member(user, "grade", grade_id)
    with session(ROLE, member.context()) as db:
        grade = db.scalar(text("SELECT public.grade_detail(:id)"), {"id": grade_id})
        if grade is None:
            raise ApiError("not_found")
        rows = review_rows(db, UUID(grade["assignment_id"]))
        audit.append(  # BO3 measures review time from this row to approve_release
            db,
            actor_kind="user",
            actor_id=str(user.id),
            on_behalf_of=user.id,
            course_id=member.course_id,
            action="open_review",
            decision="allowed",
            args={"proposed_grade_id": grade_id},
        )
    return {
        **next(r for r in rows if r["id"] == grade["id"]),
        "assignment_id": grade["assignment_id"],
        "assignment_title": grade["assignment_title"],
        "criteria": [_criterion(c, grade) for c in grade["criteria"] or []],
        "citations": grade["citations"],
    }


# ---------------------------------------------------------------- approve


class ApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposed_grade_ids: Annotated[list[UUID], Field(min_length=1, max_length=MAX_BATCH)]
    score_changes: dict[UUID, dict[UUID, StrictInt | StrictFloat]] | None = None


def _check_scores(grade: dict, changes: dict[str, float]) -> None:
    """Every criterion has a score, and each change is 0 to its maximum in steps of 0.5."""
    maximum = {c["id"]: c["max_points"] for c in grade["criteria"] or []}
    complete = set(_scores(grade) | changes) == set(maximum)
    if not complete or not all(0 <= v <= maximum[k] and v * 2 % 1 == 0 for k, v in changes.items()):
        raise ApiError("invalid_request")


@router.post("/proposed-grades/approve")
def approve(
    body: ApproveRequest, user: Annotated[CurrentUser, Depends(require_reauth)]
) -> dict[str, int]:
    """Approve and release (R10). Everything that can be refused is checked before
    approve_grades(), which can't undo an approval if the release is refused."""
    ids = body.proposed_grade_ids
    changes = {
        grade: {str(criterion): score for criterion, score in scores.items()}
        for grade, scores in (body.score_changes or {}).items()
    }
    member = grading_member(user, "grade", ids[0])
    with session(ROLE, member.context()) as db:
        assignments = set()
        for grade_id in ids:
            grade = db.scalar(text("SELECT public.grade_detail(:id)"), {"id": grade_id})
            if grade is None:  # unknown, or in another course
                raise ApiError("not_found")
            _check_scores(grade, changes.get(grade_id, {}))
            assignments.add(UUID(grade["assignment_id"]))
        if len(ids) > 1:  # C36: a flagged grade goes alone. Only review_rows knows `outlier`.
            rows = [row for a in assignments for row in review_rows(db, a)]
            if any(row["flags"] and UUID(row["id"]) in ids for row in rows):
                raise ApiError("invalid_request")

    def release(_context, _session_id, items) -> ReleaseOutcome:
        sent = [
            {"proposed_grade_id": str(i.proposed_grade_id), "overrides": i.overrides} for i in items
        ]
        return ReleaseOutcome(**internal.release("release-grades", member, items=sent))

    try:
        return approve_grades(member.context(), user.session_id, ids, changes, release=release)
    except ReleaseRefused as refused:
        raise ApiError(refused.code) from None


@router.get("/submissions/{submission_id}/extracted-text")
def extracted_text(submission_id: UUID, user: SignedIn) -> dict[str, Any]:
    """Exactly the string the grader read, hidden text included (C36, T-04)."""
    member = grading_member(user, "submission", submission_id)
    with session(ROLE, member.context()) as db:
        found = db.scalar(text("SELECT public.graded_text(:id)"), {"id": submission_id})
    return {"submission_id": submission_id, "text": found}
