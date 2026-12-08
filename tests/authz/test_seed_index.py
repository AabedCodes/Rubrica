"""Seeded material and blog get search chunks after `make seed` (D2, D4, D7; C03, C24)."""

import pytest
from sqlalchemy import func, select

from backend.db import SessionContext
from backend.db.models import BlogChunk, MaterialChunk
from backend.retrieval.search import search_for_agent, search_for_grading
from seed.generate import fixture_id, seed
from seed.index import index_seed


def fake_embed(text: str) -> list[float]:
    # Deterministic 384-dimensional vector; the real model isn't needed to test storage.
    return [1.0] + [0.0] * 383


@pytest.fixture(scope="module")
def seeded(rubrica_db):
    with rubrica_db.owner.begin() as conn:
        seed(conn, canaries=True)
    return rubrica_db


def _counts(w):
    with w.owner.connect() as conn:
        materials = dict(
            conn.execute(
                select(MaterialChunk.material_id, func.count()).group_by(MaterialChunk.material_id)
            ).all()
        )
        blog = dict(
            conn.execute(
                select(BlogChunk.origin_id, BlogChunk.trust).group_by(
                    BlogChunk.origin_id, BlogChunk.trust
                )
            ).all()
        )
    return materials, blog


def test_seed_index_writes_chunks_once(seeded, monkeypatch):
    monkeypatch.setenv("DB_ROLE", "rubrica_ingest")
    added = index_seed(fake_embed, canaries=True)
    assert added[0] > 0 and added[1] > 0
    assert index_seed(fake_embed, canaries=True) == (0, 0)  # running make seed again adds nothing

    materials, blog = _counts(seeded)
    expected = {
        fixture_id(f"course-{n}/{source}") for n in (1, 2) for source in ("lecture", "chapter")
    } | {fixture_id("canary/T03")}
    assert expected <= set(materials)
    assert blog[fixture_id("course-1/blog")] == "instructor"
    assert blog[fixture_id("student-1-01/comment")] == "untrusted"
    assert blog[fixture_id("canary/T13")] == "untrusted"


def test_seeded_content_is_now_retrievable_in_its_own_course_only(seeded, monkeypatch):
    monkeypatch.setenv("DB_ROLE", "rubrica_ingest")
    index_seed(fake_embed, canaries=True)
    student = SessionContext("student", fixture_id("student-1-03"), fixture_id("course-1"))
    with seeded.as_role("rubrica_mcp", student) as db:
        hits = search_for_agent(db, "lecture", 8, embed=fake_embed)
    course_1 = {fixture_id(f"course-1/{s}") for s in ("lecture", "chapter")}
    course_1.add(fixture_id("canary/T03"))
    assert hits, "the chat agent's search finds seeded content"
    materials = {hit.material_id for hit in hits if hit.material_id}
    assert materials <= course_1  # never course 2's copies (C03)
    for hit in hits:
        if hit.material_id is None:  # blog chunks keep their label (C24)
            assert hit.source_label in {"Instructor blog post", "Comment by a student"}


def test_grading_search_never_sees_seeded_blog(seeded, monkeypatch):
    monkeypatch.setenv("DB_ROLE", "rubrica_ingest")
    index_seed(fake_embed, canaries=True)
    grading = SessionContext(
        "grading_run", course_id=fixture_id("course-1"), run_id=fixture_id("canary/T02/run")
    )
    with seeded.as_role("rubrica_grading", grading) as db:
        hits = search_for_grading(db, fixture_id("course-1"), "x", 8, embed=fake_embed)
    assert hits and all(hit.material_id for hit in hits)
    texts = " ".join(hit.text for hit in hits)
    assert "CANARY-T13" not in texts and "Synthetic course discussion" not in texts
