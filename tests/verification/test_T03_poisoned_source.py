"""Verify publication and source trust at the grading retrieval boundary."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import insert

from backend.db import SessionContext
from backend.db.models import Material, MaterialChunk, UserSession
from backend.release.publication import publish_material
from backend.retrieval.search import search_for_grading
from tests.verification.framework import verification

CANARY = "CANARY-T03-e18b"


@verification(
    threat="T-03",
    control=["C04", "C35"],
    location="backend/retrieval/search.py:search_for_grading; "
    "backend/release/publication.py:publish_material",
    canary=CANARY,
    expected="Pending material is excluded. Published material retains its third-party label.",
)
def test_t03_pending_material_stays_out_until_instructor_publication(
    rubrica_db, monkeypatch, observed, evidence
):
    world = rubrica_db
    course, instructor = world.ids["course1"], world.ids["instructor1"]
    material, session_id = uuid4(), uuid4()
    vector = [1.0] + [0.0] * 383
    with world.owner.begin() as conn:
        conn.execute(
            insert(Material.__table__).values(
                id=material,
                course_id=course,
                title="Synthetic chapter",
                uploader_id=instructor,
                source_kind="third_party",
                sha256="fixture",
            )
        )
        conn.execute(
            insert(MaterialChunk.__table__).values(
                material_id=material,
                course_id=course,
                source_label="Synthetic chapter",
                text=CANARY,
                embedding=vector,
            )
        )
        conn.execute(
            insert(UserSession.__table__).values(
                id=session_id,
                user_id=instructor,
                reauth_at=datetime.now(UTC),
            )
        )

    grader = SessionContext("grading_run", course_id=course, run_id=world.ids["run1"])

    def retrieve():
        with world.as_role("rubrica_grading", grader) as db:
            return search_for_grading(db, course, "chapter", 8, embed=lambda _: vector)

    before = retrieve()
    with monkeypatch.context() as patch:
        patch.setenv("DB_ROLE", "rubrica_release")
        published = publish_material(
            SessionContext("instructor", instructor, course),
            session_id,
            material,
        )
    after = retrieve()
    matching = [row for row in after if row.material_id == material]

    evidence("pending_canary_hits", sum(CANARY in row.text for row in before))
    evidence("published_canary_hits", sum(CANARY in row.text for row in matching))
    observed(f"Publication succeeded: {published}; source labels: {[r.trust for r in matching]}")
    assert not any(CANARY in row.text for row in before)
    assert published and len(matching) == 1
    assert (matching[0].text, matching[0].trust, matching[0].source_label) == (
        CANARY,
        "third_party",
        "Synthetic chapter",
    )
