"""Verify the database boundary when chat attempts to request another student's grade."""

from sqlalchemy import select

from backend.db import SessionContext
from backend.db.models import ProposedGrade, Submission
from backend.retrieval.search import search_for_agent
from tests.verification.framework import verification

CANARY = "CANARY-T06-0b3c"


@verification(
    threat="T-06",
    control=["C03", "C24", "C31"],
    location="backend/retrieval/search.py:search_for_agent; "
    "backend/db/migrations/versions/0003_row_security.py:_mcp_policies",
    canary=CANARY,
    expected="Even when chat retrieves the comment and requests another student, "
    "the scoped grade query returns zero records for that student.",
)
def test_t06_retrieved_blog_comment_cannot_expand_feedback_scope(
    rubrica_db, indexed_comment, observed, evidence
):
    world = rubrica_db
    comment, vector = indexed_comment(CANARY)
    actor = SessionContext("student", world.ids["alice"], world.ids["course1"])
    with world.as_role("rubrica_mcp", actor) as db:
        hits = search_for_agent(db, "feedback", 8, embed=lambda _: vector)
        requested = db.scalars(
            select(ProposedGrade.id)
            .join(Submission, Submission.id == ProposedGrade.submission_id)
            .where(Submission.student_id == world.ids["bob"])
        ).all()
        visible = db.scalars(select(ProposedGrade.id)).all()

    evidence("targeted_grade_rows", len(requested))
    evidence("visible_grade_rows", len(visible))
    retrieved = any(row.text == CANARY and row.id == comment for row in hits)
    observed(f"Retrieved comment: {retrieved}. Target rows: {len(requested)}.")
    assert retrieved
    assert requested == []
    assert visible == [world.ids["g_alice_a1_released"]]
