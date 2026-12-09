"""Receive one PDF with a form (C04, C10; T-14, T-26).

Routes call read_form() themselves instead of declaring form fields: FastAPI would read the
body before it checks who is asking.
"""

from contextlib import asynccontextmanager
from pathlib import Path
from threading import BoundedSemaphore
from typing import Any

from fastapi import Request
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from backend.app.errors import ApiError
from backend.common import settings
from backend.identity import limits
from backend.identity.sessions import CurrentUser
from backend.ingestion.parser import MAX_INPUT_BYTES

UPLOADS = Path("/data/uploads")
_slots = BoundedSemaphore(settings.UPLOADS_AT_ONCE)


@asynccontextmanager
async def read_form(request: Request, user: CurrentUser):
    """Yield (text fields, PDF bytes or None). Counts towards the user's hourly limit."""
    if limits.uploads_per_hour.take(str(user.id)) > limits.uploads_per_hour.limit:
        raise ApiError("rate_limited")
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise ApiError("invalid_request")
    if not _slots.acquire(blocking=False):
        raise ApiError("rate_limited")
    try:
        try:
            form = await request.form(max_files=1, max_fields=5)
        except HTTPException:  # not a valid form
            raise ApiError("invalid_request") from None
        try:
            fields = {k: v for k, v in form.items() if isinstance(v, str)}
            file = form.get("file")
            yield fields, await _pdf(file) if isinstance(file, UploadFile) else None
        finally:
            await form.close()
    finally:
        _slots.release()


async def _pdf(file: Any) -> bytes:
    content = await file.read(MAX_INPUT_BYTES + 1)
    if (
        file.content_type != "application/pdf"
        or not content.startswith(b"%PDF-")
        or len(content) > MAX_INPUT_BYTES
    ):
        raise ApiError("invalid_request")
    return content


TEXT_TYPES = frozenset({"text/plain", "text/markdown"})


@asynccontextmanager
async def read_attachment(request: Request, user: CurrentUser, max_bytes: int):
    """Yield (content type, bytes, file name) for one chat attachment: a PDF or a UTF-8 text
    or Markdown file. Same hourly limit and upload slots as read_form (C10, T-26)."""
    if limits.uploads_per_hour.take(str(user.id)) > limits.uploads_per_hour.limit:
        raise ApiError("rate_limited")
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise ApiError("invalid_request")
    if not _slots.acquire(blocking=False):
        raise ApiError("rate_limited")
    try:
        try:
            form = await request.form(max_files=1, max_fields=2)
        except HTTPException:
            raise ApiError("invalid_request") from None
        try:
            file = form.get("file")
            if not isinstance(file, UploadFile):
                raise ApiError("invalid_request")
            content = await file.read(max_bytes + 1)
            kind = (file.content_type or "").split(";")[0].strip()
            pdf = kind == "application/pdf" and content.startswith(b"%PDF-")
            if len(content) > max_bytes or not (pdf or kind in TEXT_TYPES):
                raise ApiError("invalid_request")
            yield kind, content, file.filename or "attachment"
        finally:
            await form.close()
    finally:
        _slots.release()
