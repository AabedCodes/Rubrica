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
