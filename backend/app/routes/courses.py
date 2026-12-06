"""The caller's courses (E4; 01-interfaces.md §10.2; C29)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select

from backend.app.errors import ApiError
from backend.app.security import ROLE, Member, SignedIn, require_course_member
from backend.db.models import Course, Enrollment
from backend.db.session import SessionContext, session

router = APIRouter()
_COURSES = select(Course.id, Course.code, Course.title, Enrollment.role).join(
    Enrollment, Enrollment.course_id == Course.id
)


def _body(row) -> dict[str, str]:
    return {"id": str(row.id), "code": row.code, "title": row.title, "role": row.role}


@router.get("/courses")
def list_courses(user: SignedIn) -> list[dict[str, str]]:
    with session(ROLE, SessionContext(user.role, user.id)) as db:
        rows = db.execute(_COURSES.where(Enrollment.user_id == user.id).order_by(Course.code))
        return [_body(row) for row in rows]


@router.get("/courses/{course_id}")
def get_course(member: Annotated[Member, Depends(require_course_member)]) -> dict[str, str]:
    with session(ROLE, member.context()) as db:
        row = db.execute(
            _COURSES.where(Enrollment.user_id == member.user.id, Course.id == member.course_id)
        ).one_or_none()
    if row is None:
        raise ApiError("not_found")
    return _body(row)
