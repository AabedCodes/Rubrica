"""B3: who may call each route (C29; T-05, T-14, T-27).

ROUTES lists every /api route and what a wrong caller gets. A new route fails
test_b3_every_route_is_listed until it is added here.
"""

from uuid import uuid4

import pytest
from fastapi.routing import APIRoute

from backend.app.main import ROUTERS
from tests.support.api_clients import make_client

PUBLIC = {
    ("GET", "/auth/csrf"),
    ("POST", "/auth/login"),
    ("POST", "/auth/totp"),
    ("POST", "/auth/logout"),
}
SIGNED_IN = {("POST", "/auth/reauth"), ("GET", "/me"), ("GET", "/courses")}

# Answers for a student of the course and for an instructor of another course. None: allowed
# past the access check. Placeholders are filled with course 1's records.
FORBIDDEN, HIDDEN = ("forbidden", "not_found"), ("not_found", "not_found")
MEMBER = (None, "not_found")
ROUTES = {
    ("GET", "/courses/{course_id}"): MEMBER,
    ("GET", "/courses/{course_id}/controls"): MEMBER,
    ("POST", "/courses/{course_id}/pause"): FORBIDDEN,
    ("POST", "/courses/{course_id}/resume"): FORBIDDEN,
    ("POST", "/courses/{course_id}/chat"): MEMBER,
    ("POST", "/courses/{course_id}/chat/attachments"): MEMBER,
    ("POST", "/courses/{course_id}/instructor-agent"): FORBIDDEN,
    ("GET", "/courses/{course_id}/drafts"): FORBIDDEN,
    ("GET", "/drafts/{draft_id}"): HIDDEN,
    ("POST", "/drafts/{draft_id}/accept"): HIDDEN,
    ("POST", "/drafts/{draft_id}/reject"): HIDDEN,
    ("GET", "/courses/{course_id}/appeals"): FORBIDDEN,
    ("POST", "/submissions/{submission_id}/appeals"): MEMBER,
    ("GET", "/grade-change-proposals/{proposal_id}"): HIDDEN,
    ("POST", "/grade-change-proposals/{proposal_id}/decide"): HIDDEN,
    ("POST", "/assignments/{assignment_id}/grading-runs"): HIDDEN,
    ("GET", "/assignments/{assignment_id}/proposed-grades"): HIDDEN,
    ("GET", "/proposed-grades/{grade_id}"): HIDDEN,
    ("POST", "/proposed-grades/approve"): FORBIDDEN,
    ("GET", "/submissions/{submission_id}/extracted-text"): HIDDEN,
    ("GET", "/courses/{course_id}/assignments"): MEMBER,
    ("POST", "/courses/{course_id}/assignments"): FORBIDDEN,
    ("GET", "/assignments/{assignment_id}"): MEMBER,
    ("PUT", "/assignments/{assignment_id}/rubric"): FORBIDDEN,
    ("POST", "/assignments/{assignment_id}/publish"): FORBIDDEN,
    ("GET", "/assignments/{assignment_id}/answer-key"): FORBIDDEN,
    ("PUT", "/assignments/{assignment_id}/answer-key"): FORBIDDEN,
    ("POST", "/assignments/{assignment_id}/answer-key/accept"): FORBIDDEN,
    ("POST", "/assignments/{assignment_id}/submissions"): MEMBER,
    ("GET", "/assignments/{assignment_id}/my-submission"): MEMBER,
    ("GET", "/courses/{course_id}/materials"): FORBIDDEN,
    ("POST", "/courses/{course_id}/materials"): FORBIDDEN,
    ("GET", "/materials/{material_id}/extracted-text"): HIDDEN,
    ("POST", "/materials/{material_id}/publish"): FORBIDDEN,
    ("GET", "/courses/{course_id}/library"): MEMBER,  # students: published only (0019)
    ("GET", "/materials/{material_id}/file"): HIDDEN,
    ("GET", "/courses/{course_id}/blog/posts"): MEMBER,
    ("POST", "/courses/{course_id}/blog/posts"): FORBIDDEN,
    ("POST", "/posts/{post_id}/comments"): MEMBER,
    ("DELETE", "/posts/{post_id}"): FORBIDDEN,
    ("DELETE", "/comments/{comment_id}"): HIDDEN,
    ("GET", "/courses/{course_id}/manual-queue"): FORBIDDEN,
    ("POST", "/manual-queue/{item_id}/resolve"): FORBIDDEN,
    ("GET", "/courses/{course_id}/audit"): FORBIDDEN,
    ("GET", "/assignments/{assignment_id}/export.csv"): HIDDEN,
}
# Valid bodies, so that a refusal comes from the access check and not from validation.
BODIES = {
    "/pause": {"reason": "Synthetic"},
    "/chat": {"message": "Synthetic"},
    "/instructor-agent": {"message": "Synthetic"},
    "/appeals": {"reason_text": "Synthetic"},
    "/decide": {"decision": "reject"},
    "/approve": {"proposed_grade_ids": ["{grade_id}"]},
    "/assignments": {"title": "T", "instructions": "", "due_at": "2030-01-01T00:00:00Z"},
    "/rubric": {"criteria": [{"label": "L", "max_points": 1, "kind": "open"}]},
    "/answer-key": {"entries": [{"criterion_id": "{criterion_id}", "content": "x"}]},
    "/posts": {"body": "Synthetic"},
    "/comments": {"body": "Synthetic"},
    "/resolve": {"scores": {"{criterion_id}": 1}},
}


def _fill(value: str, ids: dict) -> str:
    known = {
        "course_id": ids["course1"],
        "assignment_id": ids["a1"],
        "submission_id": ids["s_alice_a1"],
        "grade_id": ids["g_bob_a1_released"],
        "criterion_id": ids["criterion_a1"],
        "post_id": ids["post_c1"],
    }
    for name in ("draft_id", "proposal_id", "material_id", "item_id", "comment_id"):
        known[name] = uuid4()
    return value.format(**known)


def _body(path: str, ids: dict):
    def fill(value):
        if isinstance(value, str):
            return _fill(value, ids) if value.startswith("{") else value
        if isinstance(value, list):
            return [fill(v) for v in value]
        if isinstance(value, dict):
            return {fill(k): fill(v) for k, v in value.items()}
        return value

    return fill(BODIES.get("/" + path.rsplit("/", 1)[1]))


def test_b3_every_route_is_listed():
    served = {
        (method, route.path)
        for router in ROUTERS
        for route in router.routes
        if isinstance(route, APIRoute)
        for method in route.methods
    }
    assert served == PUBLIC | SIGNED_IN | set(ROUTES)


def test_b3_every_route_needs_a_session(rubrica_db):
    anonymous = make_client(rubrica_db)
    answers = {
        (m, p): anonymous.request(m, _fill(p, rubrica_db.ids), _body(p, rubrica_db.ids)).error
        for m, p in SIGNED_IN - {("POST", "/auth/reauth")} | set(ROUTES)
    }
    assert set(answers.values()) == {"unauthenticated"}, answers


@pytest.mark.parametrize(("who", "column"), [("alice", 0), ("instructor2", 1)])
def test_b3_wrong_callers_are_refused(rubrica_db, who, column):
    client = make_client(rubrica_db, who)
    if who == "instructor2":
        client.reauth()  # so the refusal isn't about the missing code
    ids = rubrica_db.ids
    expected = {route: answers[column] for route, answers in ROUTES.items() if answers[column]}
    got = {(m, p): client.request(m, _fill(p, ids), _body(p, ids)).error for m, p in expected}
    assert got == expected
