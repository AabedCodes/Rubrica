"""Manual queue, audit view and grade export (D3, D9, E11; 01-interfaces.md §10.2; C09, C11,
C28, C29, C30; T-32, T-34). Instructors of the course only."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from backend.app import internal
from backend.app.errors import ApiError
from backend.app.records import content_instructor, grading_member
from backend.app.routes.assignments import Reauthenticated, Score
from backend.app.security import ROLE, Member, SignedIn, require_course_instructor
from backend.db.session import session
from backend.sinks.grade_export import export_grades_csv

router = APIRouter()

Instructor = Annotated[Member, Depends(require_course_instructor)]
AUDIT_ROWS = 200


class Resolve(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    scores: Annotated[dict[UUID, Score], Field(min_length=1, max_length=30)]


def _queue(member: Member) -> list[dict[str, Any]]:
    with session(ROLE, member.context()) as db:
        return db.scalar(text("SELECT public.course_manual_queue()"))


@router.get("/courses/{course_id}/manual-queue")
def manual_queue(member: Instructor) -> list[dict[str, Any]]:
    return _queue(member)


@router.post("/manual-queue/{item_id}/resolve")
def resolve(item_id: UUID, body: Resolve, user: Reauthenticated) -> dict[str, Any]:
    """Releases the grade, so it needs re-authentication like any release (C28, R10)."""
    member = content_instructor(user, "queue", item_id)
    scores = {str(k): v for k, v in body.scores.items()}
    internal.release("record-manual-grade", member, queue_id=item_id, scores=scores)
    return next(i for i in _queue(member) if i["id"] == str(item_id))


@router.get("/courses/{course_id}/audit")
def audit_view(member: Instructor) -> dict[str, Any]:
    """The newest rows and alerts of this course, and whether the whole chain is intact."""
    with session(ROLE, member.context()) as db:
        return db.scalar(text("SELECT public.course_audit(:n)"), {"n": AUDIT_ROWS})


@router.get("/assignments/{assignment_id}/export.csv")
def export(assignment_id: UUID, user: SignedIn) -> Response:
    member = grading_member(user, "assignment", assignment_id)
    try:
        name, content = export_grades_csv(member.context(), assignment_id)
    except LookupError:  # no rubric yet
        raise ApiError("not_found") from None
    headers = {"Content-Disposition": f'attachment; filename="{name}"'}
    return Response(content, media_type="text/csv; charset=utf-8", headers=headers)
