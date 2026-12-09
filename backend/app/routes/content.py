"""Course materials and the blog (D6, D7; 01-interfaces.md §10.2; C04, C24, C28, C29; T-03,
T-06, T-14). Publishing material goes through the release service."""

import re
from hashlib import sha256
from typing import Annotated, Any
from uuid import UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import insert, text

from backend.app import course_content, internal, uploads
from backend.app.errors import ApiError
from backend.app.records import content_instructor, content_member
from backend.app.routes.assignments import Reauthenticated, log
from backend.app.security import (
    ROLE,
    Member,
    SignedIn,
    course_member,
    require_course_instructor,
    require_course_member,
)
from backend.app.uploads import read_form
from backend.db.models import BlogComment, BlogPost
from backend.db.session import SessionContext, session

router = APIRouter()

Instructor = Annotated[Member, Depends(require_course_instructor)]


# ---------------------------------------------------------------- materials


def _materials(member: Member) -> list[dict[str, Any]]:
    with session(ROLE, member.context()) as db:
        return db.scalar(text("SELECT public.course_materials()"))


def _material(member: Member, material_id: UUID) -> dict[str, Any]:
    for material in _materials(member):
        if material["id"] == str(material_id):
            return material
    raise ApiError("not_found")


@router.get("/courses/{course_id}/materials")
def materials(member: Instructor) -> list[dict[str, Any]]:
    return _materials(member)


def _upload(member: Member, fields: dict, pdf: bytes | None) -> dict[str, Any]:
    title = fields.get("title", "")
    if pdf is None or "\x00" in title:
        raise ApiError("invalid_request")
    try:
        created = course_content.upload_material(
            member.context(),
            title=title,
            source_kind=fields.get("source_kind", ""),
            content_type="application/pdf",
            content=pdf,
            upload_dir=uploads.UPLOADS,
        )
    except ValueError:
        raise ApiError("invalid_request") from None
    with session(ROLE, member.context()) as db:
        log(db, member, "upload_material", created["id"], after="pending")
    return _material(member, created["id"])


@router.post("/courses/{course_id}/materials", status_code=201)
async def upload_material(request: Request, member: Instructor) -> dict[str, Any]:
    async with read_form(request, member.user) as (fields, pdf):
        return await run_in_threadpool(_upload, member, fields, pdf)


@router.get("/materials/{material_id}/extracted-text")
def material_text(material_id: UUID, user: SignedIn) -> dict[str, Any]:
    """Every indexed chunk, in order (C04). Neighbouring chunks share 30 words."""
    member = content_instructor(user, "material", material_id)
    with session(ROLE, member.context()) as db:
        found = db.scalar(text("SELECT public.material_chunk_texts(:id)"), {"id": material_id})
    chunks = found["chunks"]
    # index_material() derives each chunk's ID from its position.
    prefix = f"v{found['version']}/chunk"
    ids = [str(uuid5(material_id, f"{prefix}/{index}")) for index in range(len(chunks))]
    ordered = [chunks.pop(i) for i in ids if i in chunks] + list(chunks.values())
    return {"material_id": material_id, "text": "\n\n".join(ordered)}


@router.get("/courses/{course_id}/library")
def library(member: Annotated[Member, Depends(require_course_member)]) -> list[dict[str, Any]]:
    """Material a member may open: published for students, everything for instructors."""
    with session(ROLE, member.context()) as db:
        rows = db.scalar(text("SELECT public.course_library()"))
    return [{**row, "has_file": (uploads.UPLOADS / row["id"]).is_file()} for row in rows]


@router.get("/materials/{material_id}/file")
def material_file(material_id: UUID, user: SignedIn) -> Response:
    """The uploaded PDF, shown inline like an LMS (C29: enrolled; students: published only).

    Served only if it still matches the SHA-256 stored at upload, so a file changed on the
    volume isn't passed on. security_middleware lets this one route be framed by our own
    pages, nothing else (frame-ancestors 'self').
    """
    with session(ROLE, SessionContext(user.role, user.id)) as db:
        found = db.scalar(text("SELECT public.viewable_material(:id)"), {"id": material_id})
    if found is None:
        raise ApiError("not_found")
    course_member(user, UUID(found["course_id"]))
    path = uploads.UPLOADS / str(material_id)
    content = path.read_bytes() if path.is_file() else b""
    if not content.startswith(b"%PDF-") or sha256(content).hexdigest() != found["sha256"]:
        raise ApiError("not_found")  # seeded text material has no PDF
    name = re.sub(r"[^A-Za-z0-9 ._-]+", "", found["title"])
    name = re.sub(r"\s+", " ", name).strip()[:80] or "material"
    return Response(
        content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{name}.pdf"'},
    )


@router.post("/materials/{material_id}/publish")
def publish_material(material_id: UUID, user: Reauthenticated) -> dict[str, Any]:
    member = content_instructor(user, "material", material_id)
    internal.release("publish-material", member, material_id=material_id)
    return _material(member, material_id)


# ---------------------------------------------------------------- blog


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: Annotated[
        str, Field(min_length=1, max_length=5000, pattern=r"^[^\x00]*[^\s\x00][^\x00]*$")
    ]

    def stored(self) -> dict[str, str]:
        return {"body": self.body, "sha256": sha256(self.body.encode()).hexdigest()}


def _blog(member: Member) -> list[dict[str, Any]]:
    with session(ROLE, member.context()) as db:
        return db.scalar(text("SELECT public.course_blog()"))


@router.get("/courses/{course_id}/blog/posts")
def posts(member: Annotated[Member, Depends(require_course_member)]) -> list[dict[str, Any]]:
    return _blog(member)


@router.post("/courses/{course_id}/blog/posts", status_code=201)
def create_post(body: Entry, member: Instructor) -> dict[str, Any]:
    entry = uuid4()
    values = {"course_id": member.course_id, "author_id": member.user.id, **body.stored()}
    with session(ROLE, member.context()) as db:
        db.execute(insert(BlogPost.__table__).inline().values(id=entry, **values))
        log(db, member, "create_post", entry)
    return next(p for p in _blog(member) if p["id"] == str(entry))


@router.post("/posts/{post_id}/comments", status_code=201)
def comment(post_id: UUID, body: Entry, user: SignedIn) -> dict[str, Any]:
    member = content_member(user, "post", post_id)
    entry = uuid4()
    values = {"post_id": post_id, "author_id": user.id, **body.stored()}
    with session(ROLE, member.context()) as db:
        db.execute(insert(BlogComment.__table__).inline().values(id=entry, **values))
        log(db, member, "create_comment", entry)
    return next(c for p in _blog(member) for c in p["comments"] if c["id"] == str(entry))


def _delete(user: SignedIn, kind: str, entry_id: UUID) -> None:
    member = content_instructor(user, kind, entry_id)
    with session(ROLE, member.context()) as db:
        gone = db.scalar(
            text("SELECT public.delete_blog_entry(:kind, :id)"), {"kind": kind, "id": entry_id}
        )
        if not gone:
            raise ApiError("not_found")
        log(db, member, f"delete_{kind}", entry_id)


@router.delete("/posts/{post_id}", status_code=204)
def delete_post(post_id: UUID, user: SignedIn) -> None:
    _delete(user, "post", post_id)


@router.delete("/comments/{comment_id}", status_code=204)
def delete_comment(comment_id: UUID, user: SignedIn) -> None:
    _delete(user, "comment", comment_id)
