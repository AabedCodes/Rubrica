"""Database operations for the authenticated assignment and material routes."""

from datetime import datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from sqlalchemy import insert, select

from backend.db import SessionContext, session
from backend.db.models import Assignment, Job, Material
from backend.ingestion.parser import MAX_INPUT_BYTES

_ROLE = "rubrica_web"
_UPLOADS = Path("/data/uploads")


def _instructor(context: SessionContext) -> None:
    if context.actor_kind != "instructor" or context.course_id is None:
        raise PermissionError("Instructor course context required")


def _title(value: str) -> str:
    result = value.strip()
    if not 0 < len(result) <= 200:
        raise ValueError("Invalid title")
    return result


def list_assignments(context: SessionContext) -> list[dict]:
    if context.actor_kind not in {"student", "instructor"} or context.course_id is None:
        raise PermissionError("Course context required")
    fields = (
        Assignment.id,
        Assignment.course_id,
        Assignment.title,
        Assignment.status,
        Assignment.due_at,
    )
    with session(_ROLE, context) as db:
        rows = db.execute(
            select(*fields)
            .where(Assignment.course_id == context.course_id)
            .order_by(Assignment.due_at, Assignment.id)
        )
        return [dict(row) for row in rows.mappings()]


def create_assignment(
    context: SessionContext, *, title: str, instructions: str, due_at: datetime
) -> dict:
    _instructor(context)
    if due_at.utcoffset() is None or len(instructions) > 20_000:
        raise ValueError("Invalid assignment")
    values = {
        "id": uuid4(),
        "course_id": context.course_id,
        "title": _title(title),
        "instructions": instructions,
        "status": "draft",
        "due_at": due_at,
        "created_by": context.user_id,
        "version": 1,
    }
    with session(_ROLE, context) as db:
        db.execute(insert(Assignment.__table__).inline().values(**values))
    return values


def upload_material(
    context: SessionContext,
    *,
    title: str,
    source_kind: str,
    content_type: str,
    content: bytes,
    upload_dir: Path = _UPLOADS,
) -> dict:
    _instructor(context)
    if (
        content_type != "application/pdf"
        or source_kind not in {"instructor", "third_party"}
        or not content.startswith(b"%PDF-")
        or len(content) > MAX_INPUT_BYTES
    ):
        raise ValueError("Invalid material upload")
    material = uuid4()
    values = {
        "id": material,
        "course_id": context.course_id,
        "title": _title(title),
        "source_kind": source_kind,
        "uploader_id": context.user_id,
        "sha256": sha256(content).hexdigest(),
        "status": "pending",
        "version": 1,
    }
    payload = {
        "material_id": str(material),
        "upload_id": str(material),
        "course_id": str(context.course_id),
        "content_type": content_type,
    }
    path = upload_dir / str(material)
    with session(_ROLE, context) as db:
        db.execute(insert(Material.__table__).inline().values(**values))
        db.execute(
            insert(Job.__table__)
            .inline()
            .values(
                kind="parse_material",
                payload=payload,
                status="queued",
            )
        )
        # The worker cannot see the job until commit. Keep the file if a
        # connection fails during commit and the transaction outcome is unknown.
        created = False
        try:
            with path.open("xb") as target:
                created = True
                target.write(content)
        except OSError:
            if created:
                path.unlink(missing_ok=True)
            raise
    return values
