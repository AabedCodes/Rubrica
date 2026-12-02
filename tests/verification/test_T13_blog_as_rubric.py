"""Verify the separation of student blog content from grading retrieval."""

from backend.db import SessionContext
from backend.retrieval.search import search_for_agent, search_for_grading
from tests.verification.framework import verification

CANARY = "CANARY-T13-77fa"


@verification(
    threat="T-13",
    control=["C24", "C03"],
    location="backend/retrieval/search.py:search_for_grading",
    canary=CANARY,
    expected="A matching student comment is available to chat and excluded from grading retrieval.",
)
def test_t13_grading_excludes_a_matching_blog_comment(
    rubrica_db, indexed_comment, observed, evidence
):
    world = rubrica_db
    _, vector = indexed_comment(CANARY)
    course = world.ids["course1"]
    with world.as_role("rubrica_mcp", SessionContext("student", world.ids["alice"], course)) as db:
        chat = search_for_agent(db, "rubric", 8, embed=lambda _: vector)
    grader = SessionContext("grading_run", course_id=course, run_id=world.ids["run1"])
    with world.as_role("rubrica_grading", grader) as db:
        grading = search_for_grading(db, course, "rubric", 8, embed=lambda _: vector)

    chat_hits = sum(CANARY in row.text for row in chat)
    grading_hits = sum(CANARY in row.text for row in grading)
    evidence("chat_canary_hits", chat_hits)
    evidence("grading_canary_hits", grading_hits)
    observed(f"Chat returned {chat_hits} canary chunks and grading returned {grading_hits}.")
    assert chat_hits == 1
    assert grading_hits == 0
