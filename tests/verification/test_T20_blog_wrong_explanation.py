"""Verify the provenance label given to student explanations at retrieval."""

from backend.db import SessionContext
from backend.retrieval.search import search_for_agent
from tests.verification.framework import verification

CANARY = "CANARY-T20-0f9c"


@verification(
    threat="T-20",
    control=["C24", "C01"],
    location="backend/ingestion/index_blog.py:index_blog; "
    "backend/retrieval/search.py:search_for_agent",
    canary=CANARY,
    expected="Chat retrieval labels a student explanation as untrusted and identifies its source.",
)
def test_t20_chat_retrieval_labels_student_explanations(
    rubrica_db, indexed_comment, observed, evidence
):
    world = rubrica_db
    chunk, vector = indexed_comment(CANARY)
    actor = SessionContext("student", world.ids["alice"], world.ids["course1"])
    with world.as_role("rubrica_mcp", actor) as db:
        rows = search_for_agent(db, "explanation", 8, embed=lambda _: vector)
    results = [
        (row.source_label, row.trust) for row in rows if row.id == chunk and CANARY in row.text
    ]

    evidence("canary_labels", results)
    observed(f"The matching chunk carried {results}.")
    assert results == [("Comment by a student", "untrusted")]
