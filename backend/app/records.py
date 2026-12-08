"""Find the course of a record named in a URL, then the caller's membership in it (C29)."""

from uuid import UUID

from sqlalchemy import text

from backend.app.errors import ApiError
from backend.app.security import ROLE, Member, course_member
from backend.db.session import SessionContext, session
from backend.identity.sessions import CurrentUser

# Drafts and proposals for the course's instructors; a submission for the student who wrote it.
_REVIEWABLE = text("SELECT public.reviewable_course(:kind, :id)")
# Assignments, proposed grades and submissions, for the course's instructors.
_GRADING = text("SELECT public.grading_course(:kind, :id)")
# Assignments, materials, blog entries and manual-queue items, for members who may see them.
_CONTENT = text("SELECT public.content_course(:kind, :id)")


def _member(query, user: CurrentUser, kind: str, record_id: UUID) -> Member:
    """404 for anyone who can't act on the record (§10.1)."""
    with session(ROLE, SessionContext(user.role, user.id)) as db:
        course_id = db.scalar(query, {"kind": kind, "id": record_id})
    if course_id is None:
        raise ApiError("not_found")
    return course_member(user, course_id)


def member_for(user: CurrentUser, kind: str, record_id: UUID) -> Member:
    return _member(_REVIEWABLE, user, kind, record_id)


def grading_member(user: CurrentUser, kind: str, record_id: UUID) -> Member:
    return _member(_GRADING, user, kind, record_id)


def content_member(user: CurrentUser, kind: str, record_id: UUID) -> Member:
    return _member(_CONTENT, user, kind, record_id)


def content_instructor(user: CurrentUser, kind: str, record_id: UUID) -> Member:
    """403 for a student who may see the record, 404 for anyone who may not."""
    member = content_member(user, kind, record_id)
    if member.role != "instructor":
        raise ApiError("forbidden")
    return member


def expected_text(value: dict | None) -> str | None:
    """How screens show an objective answer (§3.1 `expected`), e.g. "B" or "3.5 ± 0.01"."""
    if value is None:
        return None
    if value["type"] == "numeric" and value.get("tolerance"):
        return f"{value['value']} ± {value['tolerance']}"
    return str(value["value"])
