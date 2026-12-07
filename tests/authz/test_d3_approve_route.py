"""POST /proposed-grades/approve against the real database (D3; R10, C05, C28, C29, C36)."""

from urllib.error import URLError
from uuid import uuid4

import pytest

from backend.app import internal
from tests.support.api_clients import make_client
from tests.support.grading import gradable_assignment
from tests.support.mcp import audit_rows

BODIES = {"alice": "First answer.", "bob": "Second answer."}
PENDING = {"alice": "pending", "bob": "pending"}


@pytest.fixture
def graded(rubrica_db, monkeypatch):
    """Both submissions graded 3 of 5, and the instructor re-authenticated."""
    with gradable_assignment(rubrica_db, monkeypatch, BODIES) as grading:
        grading.start()
        grading.client.reauth()
        yield grading


def test_r10_batch_is_released_and_emailed(graded):
    assert graded.approve("alice", "bob").json == {"released": 2}
    assert graded.statuses() == {"alice": "released", "bob": "released"}
    assert sorted(m["To"] for m in graded.emails) == ["alice@example.edu", "bob@example.edu"]
    assert graded.approve("alice").error == "not_found"  # already released
    assert len(graded.emails) == 2


def test_r10_score_change_is_released_and_audited(graded):
    key = str(graded.criteria["open"])
    assert graded.approve("alice", changes={"alice": {key: 3.5}}).json == {"released": 1}
    assert graded.review()["alice"]["total"] == 4.5
    assert audit_rows(graded.world, "approve_release")


@pytest.mark.parametrize("score", [-0.5, 4.5, 1.25, "3", True, None])
def test_c02_bad_score_leaves_the_grade_pending(graded, score):
    changes = {"alice": {str(graded.criteria["open"]): score}}
    assert graded.approve("alice", changes=changes).error == "invalid_request"
    assert graded.statuses() == PENDING and graded.emails == []


def test_c02_change_must_name_a_listed_grade_and_its_criteria(graded):
    key = str(graded.criteria["open"])
    assert graded.approve("alice", changes={"bob": {key: 3}}).error == "invalid_request"
    wrong = {"alice": {str(uuid4()): 1}}
    assert graded.approve("alice", changes=wrong).error == "invalid_request"
    assert graded.approve("alice", "alice").error == "invalid_request"
    assert graded.statuses() == PENDING


def test_c36_flagged_grade_is_approved_alone(graded):
    alice = graded.review()["alice"]["id"]
    flag = "UPDATE proposed_grades SET flags = CAST(:f AS jsonb) WHERE id = :g"
    graded.sql(flag, f='{"full_marks": true}', g=alice)
    assert graded.approve("alice", "bob").error == "invalid_request"
    assert graded.statuses() == PENDING
    assert graded.approve("alice").json == {"released": 1}


def test_c36_outlier_is_not_stored_but_still_goes_alone(graded):
    key = str(graded.criteria["open"])
    add = (
        "INSERT INTO proposed_grades (id, submission_id, result_ids, status, flags, final_scores) "
        "VALUES (gen_random_uuid(), :s, '{}', 'released', '{}', "
        "jsonb_build_object(CAST(:k AS text), 0))"
    )
    for _ in range(9):  # nine released grades of 0 make both 3s outliers
        graded.sql(add, s=graded.subs["bob"], k=key)
    rows = graded.client.get(f"/assignments/{graded.assignment}/proposed-grades").json
    waiting = [r for r in rows if r["status"] == "pending"]
    assert [r["flags"] for r in waiting] == [["outlier"]] * 2
    body = {"proposed_grade_ids": [r["id"] for r in waiting]}
    assert graded.client.post("/proposed-grades/approve", body).error == "invalid_request"
    body["proposed_grade_ids"].pop()
    assert graded.client.post("/proposed-grades/approve", body).json == {"released": 1}


def test_c29_only_the_courses_instructors_can_approve(graded):
    ids = [graded.review()["alice"]["id"]]
    other = make_client(graded.world, "instructor2")
    other.reauth()
    path = "/proposed-grades/approve"
    assert other.post(path, {"proposed_grade_ids": ids}).error == "not_found"
    student = make_client(graded.world, "alice")
    assert student.post(path, {"proposed_grade_ids": ids}).error == "forbidden"
    mixed = {"proposed_grade_ids": [*ids, str(uuid4())]}
    assert graded.client.post(path, mixed).error == "not_found"
    assert graded.statuses() == PENDING


def test_c05_release_outage_can_be_retried(graded, monkeypatch):
    def down(*_args):
        raise URLError("down")

    with monkeypatch.context() as patch:
        patch.setattr(internal, "_post", down)
        assert graded.approve("alice").error == "internal"
    assert graded.statuses()["alice"] == "approved" and graded.emails == []
    assert graded.approve("alice").json == {"released": 1}
