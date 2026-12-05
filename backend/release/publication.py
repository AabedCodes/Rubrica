"""Re-authenticated publication actions (D3, C04, C05, C28)."""

from uuid import UUID

from sqlalchemy import insert, select, text, update
from sqlalchemy.orm import Session

from backend.db import SessionContext, session
from backend.db.models import Assignment, AuditEvent, Material, MaterialChunk

_ROLE = "rubrica_release"


def require_fresh_session(db: Session, session_id: UUID) -> None:
    if not db.scalar(text("SELECT public.release_session_is_fresh(:id)"), {"id": session_id}):
        raise PermissionError("Instructor re-authentication required")


def _audit_publication(
    db: Session, context: SessionContext, action: str, record: UUID, before: str
) -> None:
    db.execute(
        insert(AuditEvent.__table__)
        .inline()
        .values(
            actor_kind="user",
            actor_id=str(context.user_id),
            course_id=context.course_id,
            action=action,
            args_redacted={"id": str(record), "before": before},
            decision="allowed",
            result_summary={"id": str(record), "after": "published"},
        )
    )


def publish_assignment(context: SessionContext, session_id: UUID, assignment_id: UUID) -> bool:
    with session(_ROLE, context) as db:
        require_fresh_session(db, session_id)
        if not db.scalar(
            text("SELECT public.release_assignment_has_rubric(:id)"), {"id": assignment_id}
        ):
            return False
        table = Assignment.__table__
        changed = db.execute(
            update(table)
            .where(table.c.id == assignment_id, table.c.status == "draft")
            .values(status="published")
        )
        if changed.rowcount == 0:
            return False
        _audit_publication(db, context, "publish_assignment", assignment_id, "draft")
        return True


def publish_material(context: SessionContext, session_id: UUID, material_id: UUID) -> bool:
    with session(_ROLE, context) as db:
        require_fresh_session(db, session_id)
        material, chunks = Material.__table__, MaterialChunk.__table__
        indexed = db.scalar(select(chunks.c.id).where(chunks.c.material_id == material_id).limit(1))
        if indexed is None:
            return False
        changed = db.execute(
            update(material)
            .where(material.c.id == material_id, material.c.status == "pending")
            .values(status="published")
        )
        if changed.rowcount == 0:
            return False
        db.execute(
            update(chunks)
            .where(
                chunks.c.material_id == material_id,
                chunks.c.visibility == "pending",
            )
            .values(visibility="published")
        )
        _audit_publication(db, context, "publish_material", material_id, "pending")
        return True
