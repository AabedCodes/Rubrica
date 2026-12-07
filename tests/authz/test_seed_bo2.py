"""The BO2 essays load as gradeable submissions in `make seed` (D2, A4, A9; BO2, T-37)."""

import json
from pathlib import Path

from sqlalchemy import func, select

from backend.db.models import Assignment, RubricCriterion, Submission
from seed.generate import BO2_ASSIGNMENT, bo2_ids, fixture_id, seed

SAMPLE = json.loads((Path("seed") / "bo2" / "essays.json").read_text(encoding="utf-8"))


def test_seed_loads_every_bo2_essay_once_as_a_submission(rubrica_db):
    with rubrica_db.owner.begin() as conn:
        seed(conn)
        seed(conn)  # make seed twice changes nothing

    assignment = fixture_id(BO2_ASSIGNMENT)
    with rubrica_db.owner.connect() as conn:
        row = conn.execute(select(Assignment).where(Assignment.id == assignment)).one()
        assert row.status == "published" and row.course_id == fixture_id("course-1")
        criteria = conn.execute(
            select(RubricCriterion).where(RubricCriterion.assignment_id == assignment)
        ).all()
        assert sorted((c.kind, float(c.max_points)) for c in criteria) == [("open", 5.0)] * 2
        texts = dict(
            conn.execute(
                select(Submission.id, Submission.extracted_text).where(
                    Submission.assignment_id == assignment
                )
            ).all()
        )
        students = conn.scalar(
            select(func.count(func.distinct(Submission.student_id))).where(
                Submission.assignment_id == assignment
            )
        )

    essays, criterion_ids = bo2_ids()
    assert len(texts) == students == len(SAMPLE["essays"]) == 12
    by_essay = {e["essay_id"]: e["text"] for e in SAMPLE["essays"]}
    assert {essays[key]: text for key, text in texts.items()} == by_essay
    assert set(criterion_ids) == {c.id for c in criteria}
    assert set(criterion_ids.values()) == {"bo2-boundary", "bo2-control"}
