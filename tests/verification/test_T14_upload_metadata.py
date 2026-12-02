"""Verify the material upload operation derives identity from its trusted context."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError

from backend.app.course_content import upload_material
from backend.db import SessionContext
from backend.db.models import AnswerKey, Material
from tests.verification.framework import verification


@verification(
    threat="T-14",
    control=["C04", "C29", "C31"],
    location="backend/app/course_content.py:upload_material; "
    "backend/db/migrations/versions/0003_row_security.py:_web_policies",
    canary="input: student and cross-course instructor contexts attempt a material upload",
    expected="Both callers are denied. No materials, files, or keys are created.",
)
def test_t14_unauthorized_upload_cannot_create_a_trusted_source(
    rubrica_db, monkeypatch, tmp_path, observed, evidence
):
    world = rubrica_db
    first, second = world.ids["course1"], world.ids["course2"]
    student = SessionContext("student", world.ids["alice"], first)
    cross_course = SessionContext("instructor", world.ids["instructor1"], second)
    args = {
        "title": "Synthetic source",
        "source_kind": "instructor",
        "content_type": "application/pdf",
        "content": b"%PDF-1.4 synthetic upload",
        "upload_dir": tmp_path,
    }
    monkeypatch.setenv("DB_ROLE", "rubrica_web")
    with pytest.raises(PermissionError):
        upload_material(student, **args)
    with pytest.raises(DBAPIError) as denied:
        upload_material(cross_course, **args)

    with world.owner.connect() as db:
        materials = db.scalar(select(func.count()).select_from(Material))
        keys = db.scalar(select(func.count()).select_from(AnswerKey))
    files = len(list(tmp_path.iterdir()))
    evidence("material_rows", materials)
    evidence("answer_key_rows", keys)
    evidence("upload_files", files)
    observed(f"Both callers denied. Materials: {materials}; files: {files}; seeded keys: {keys}.")
    assert denied.value.orig.sqlstate == "42501"
    assert (materials, files, keys) == (0, 0, 1)
