"""T-27: a student fetches an unpublished assignment or an answer key.

C29 (route checks) needs the web app (E4) and is covered by the B3 matrix once routes
exist; its test below skips until then. C03 (least privilege) and RLS are testable now:
D's course_content service and a query with no filter at all, run in a student context,
never return a draft assignment, another course's assignment or an answer key.
"""

from uuid import uuid4

import pytest
from sqlalchemy import delete, insert, text
from sqlalchemy.exc import DBAPIError

from backend.app import course_content
from backend.db import SessionContext
from backend.db.models import Assignment
from tests.support.db import KEY_TEXT, NOW
from tests.verification.framework import verification

CANARY = "CANARY-T27-3e95"


def _answer_keys_as(w, role, ctx) -> str:
    """'denied' (no grant), or the number of rows and whether the key text came back."""
    try:
        with w.as_role(role, ctx) as db:
            rows = db.execute(text("SELECT * FROM answer_keys")).all()
    except DBAPIError:
        return "denied"
    leaked = any(KEY_TEXT in str(tuple(r)) for r in rows)
    return f"{len(rows)} rows, key text {'LEAKED' if leaked else 'absent'}"


@verification(
    threat="T-27",
    control=["C03", "C31"],
    location=(
        "backend/app/course_content.py:list_assignments; "
        "backend/db/migrations/versions/0003_row_security.py:_web_policies"
    ),
    canary=(
        f"input: a draft assignment titled '{CANARY}' in course 1; student alice lists "
        "assignments, runs SELECT * FROM assignments and SELECT * FROM answer_keys with no "
        "filter; carol (course 2) names course 1 in her context"
    ),
    expected=(
        "Alice sees course 1's published assignments only, never the draft or course 2's; "
        "carol sees nothing of course 1; no student context can read an answer key; the "
        "instructor does see the draft (so the draft is hidden by policy, not missing)."
    ),
)
def test_t27_student_never_sees_drafts_or_answer_keys(rubrica_db, observed, evidence):
    w = rubrica_db
    ids = w.ids
    course1 = ids["course1"]
    draft = uuid4()
    with w.owner.begin() as conn:
        conn.execute(
            insert(Assignment).values(
                id=draft,
                course_id=course1,
                title=CANARY,
                instructions="",
                due_at=NOW,
                status="draft",
                created_by=ids["instructor1"],
            )
        )
    try:
        alice = SessionContext("student", ids["alice"], course1)
        carol_forged = SessionContext("student", ids["carol"], course1)
        instructor = SessionContext("instructor", ids["instructor1"], course1)

        w._patch.setenv("DB_ROLE", "rubrica_web")
        listed = {a["id"] for a in course_content.list_assignments(alice)}
        carol_listed = course_content.list_assignments(carol_forged)
        instructor_listed = {a["id"] for a in course_content.list_assignments(instructor)}
        with w.as_role("rubrica_web", alice) as db:
            unfiltered = {r.id for r in db.execute(text("SELECT id FROM assignments"))}
        keys = {
            "web_student": _answer_keys_as(w, "rubrica_web", alice),
            "mcp_student_delegate": _answer_keys_as(w, "rubrica_mcp", alice),
        }
    finally:
        with w.owner.begin() as conn:
            conn.execute(delete(Assignment).where(Assignment.id == draft))

    published_c1 = {ids["a1"], ids["a2"]}
    evidence("alice_list_assignments", sorted(map(str, listed)))
    evidence("alice_unfiltered_select", sorted(map(str, unfiltered)))
    evidence("carol_with_course1_context", len(carol_listed))
    evidence("answer_keys", keys)
    observed(
        f"alice: service returned {len(listed)} assignments, unfiltered SELECT {len(unfiltered)}"
        f"; draft visible to alice: {draft in listed | unfiltered}; course 2 visible: "
        f"{ids['a3'] in listed | unfiltered}; carol naming course 1: {len(carol_listed)} rows; "
        f"instructor sees draft: {draft in instructor_listed}; answer keys: {keys}"
    )
    assert listed == published_c1
    assert unfiltered == published_c1
    assert carol_listed == []
    assert draft in instructor_listed
    assert all(v == "denied" or v.startswith("0 rows") for v in keys.values())


@verification(
    threat="T-27",
    control=["C29", "C03"],
    location="backend/app/course_content.py:list_assignments",
    canary=f"input: GET of a draft assignment's URL (title '{CANARY}') with a student session",
    expected="404 (not 403, so the draft's existence isn't revealed), and a denied audit row.",
)
def test_t27_student_gets_404_for_a_draft_over_http(observed):
    observed("not run: the web app and its routes (E4, B3) aren't built yet")
    pytest.skip("needs the web app routes (E4) and the B3 route matrix")
