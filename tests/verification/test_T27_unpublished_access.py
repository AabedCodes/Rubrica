"""T-27: a student fetches an unpublished assignment or an answer key.

C29 (route checks) is tested over HTTP below and by tests/authz/test_b3_routes.py. C03 (least
privilege) and RLS are tested without it:
D's course_content service and a query with no filter at all, run in a student context,
never return a draft assignment, another course's assignment or an answer key.
"""

from uuid import uuid4

from sqlalchemy import delete, insert, text
from sqlalchemy.exc import DBAPIError

from backend.app import course_content
from backend.db import SessionContext
from backend.db.models import Assignment
from tests.support.api_clients import make_client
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
    location="backend/app/records.py:content_member; backend/app/routes/assignments.py",
    canary=f"input: a draft assignment titled '{CANARY}' and answer keys, over HTTP",
    expected=(
        "A student gets 404 for the draft on every route, so its existence isn't revealed, and "
        "403 for the answer key of an assignment they can see. The instructor gets both."
    ),
)
def test_t27_student_gets_404_for_a_draft_over_http(rubrica_db, observed, evidence):
    teacher, alice = make_client(rubrica_db, "instructor1"), make_client(rubrica_db, "alice")
    course = f"/courses/{rubrica_db.ids['course1']}/assignments"
    new = {"title": CANARY, "instructions": "", "due_at": "2030-01-01T00:00:00Z"}
    draft = teacher.post(course, new).json["id"]
    try:
        paths = [f"/assignments/{draft}{x}" for x in ("", "/answer-key", "/my-submission")]
        hidden = {p.replace(draft, "draft"): alice.get(p).status for p in paths}
        listed = CANARY in str(alice.get(course).json)
        a1 = f"/assignments/{rubrica_db.ids['a1']}/answer-key"
        key = {"student": alice.get(a1), "instructor": teacher.get(a1)}
        staff = teacher.get(paths[0]).status
    finally:
        with rubrica_db.owner.begin() as conn:
            conn.execute(delete(Assignment).where(Assignment.title == CANARY))

    evidence("draft_status_for_student", hidden)
    observed(
        f"draft for student: {hidden}, listed: {listed}; for instructor: {staff}; answer key: "
        f"student {key['student'].status}, instructor {key['instructor'].status}"
    )
    assert set(hidden.values()) == {404} and not listed and staff == 200
    assert key["student"].status == 403 and KEY_TEXT.encode() not in key["student"].body
    assert key["instructor"].json["entries"][0]["content"] == KEY_TEXT
