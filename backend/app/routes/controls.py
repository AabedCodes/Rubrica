"""Pause and resume a course's agents (E10; 01-interfaces.md §10.2; C28, C29, C30).

The flag is what stops the agents: the MCP server, the model adapter and the agent routes
all read it. Revoking the tokens as well means a quick resume doesn't revive old work.
"""

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select, update

from backend.app.errors import ApiError
from backend.app.security import (
    ROLE,
    Member,
    require_course_instructor,
    require_course_member,
    require_reauth,
)
from backend.common import audit
from backend.db.models import CourseControl, User
from backend.db.session import SessionContext, session
from backend.identity import tokens

router = APIRouter()

Instructor = Annotated[Member, Depends(require_course_instructor)]
KILL_SWITCH_REASON = "All AI agents were stopped by the operators"


class PauseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[
        str, Field(min_length=1, max_length=500, pattern=r"^[^\x00]*[^\s\x00][^\x00]*$")
    ]


def _controls(member: Member) -> dict[str, Any]:
    """Students see only whether agents are paused. The kill switch outranks the course flag."""
    with session(ROLE, member.context()) as db:
        rows = db.execute(
            select(
                CourseControl.course_id,
                CourseControl.agents_paused,
                CourseControl.paused_by,
                CourseControl.paused_at,
                CourseControl.reason,
            ).where(
                or_(CourseControl.course_id.is_(None), CourseControl.course_id == member.course_id)
            )
        ).all()
    by_course = {r.course_id: r for r in rows}
    everything, course = by_course[None], by_course[member.course_id]
    body = {
        "course_id": member.course_id,
        "agents_paused": everything.agents_paused or course.agents_paused,
        "paused_by": None,
        "paused_at": None,
        "reason": None,
    }
    if member.role != "instructor" or not body["agents_paused"]:
        return body
    if everything.agents_paused:
        return {**body, "paused_at": everything.paused_at, "reason": KILL_SWITCH_REASON}
    with session(ROLE, SessionContext("system")) as db:
        name = db.scalar(select(User.display_name).where(User.id == course.paused_by))
    return {
        **body,
        "paused_by": {"id": course.paused_by, "display_name": name} if name else None,
        "paused_at": course.paused_at,
        "reason": course.reason,
    }


def _set(member: Member, action: str, reason: str | None) -> None:
    paused = reason is not None
    with session(ROLE, member.context()) as db:
        changed = db.execute(
            update(CourseControl.__table__)
            .where(CourseControl.course_id == member.course_id)
            .values(
                agents_paused=paused,
                paused_by=member.user.id if paused else None,
                paused_at=datetime.now(UTC) if paused else None,
                reason=reason,
            )
        ).rowcount
        if changed != 1:
            raise ApiError("internal")
        audit.append(
            db,
            actor_kind="user",
            actor_id=str(member.user.id),
            on_behalf_of=member.user.id,
            course_id=member.course_id,
            action=action,
            decision="allowed",
            args={"reason": reason} if paused else {},
            result_summary={"agents_paused": paused},
        )


@router.get("/courses/{course_id}/controls")
def controls(member: Annotated[Member, Depends(require_course_member)]) -> dict[str, Any]:
    return _controls(member)


@router.post("/courses/{course_id}/pause", dependencies=[Depends(require_reauth)])
def pause(body: PauseRequest, member: Instructor) -> dict[str, Any]:
    _set(member, "pause", body.reason.strip())  # first, so nothing new starts meanwhile
    with session(ROLE, SessionContext("system", course_id=member.course_id)) as db:
        tokens.revoke_for(db, course_id=member.course_id)
    return _controls(member)


@router.post("/courses/{course_id}/resume", dependencies=[Depends(require_reauth)])
def resume(member: Instructor) -> dict[str, Any]:
    _set(member, "resume", None)
    return _controls(member)
