"""C5 grading runs and review routes against the real database (C29, C30, C32, C36)."""

from urllib.error import HTTPError, URLError

import pytest

from backend.app import internal
from tests.support.api_clients import make_client
from tests.support.grading import gradable_assignment
from tests.support.mcp import audit_rows

BODIES = {"alice": "First answer.", "bob": "Second answer."}


@pytest.fixture
def grading(rubrica_db, monkeypatch):
    with gradable_assignment(rubrica_db, monkeypatch, BODIES) as world:
        yield world


def test_c5_second_run_grades_only_what_is_left(grading):
    first = grading.start()
    assert (first.status, first.json["submissions"]) == (201, 2)
    assert grading.start().json["submissions"] == 0  # nothing left, nothing handed over
    assert len(grading.handed_over) == 1
    bob = grading.review()["bob"]["id"]
    grading.sql("UPDATE proposed_grades SET status = 'rejected' WHERE id = :g", g=bob)
    assert grading.start().json["submissions"] == 1
    count = "SELECT count(*) FROM proposed_grades WHERE submission_id = :s"
    assert grading.sql(count, s=grading.subs["alice"]) == [(1,)]
    assert grading.sql(count, s=grading.subs["bob"]) == [(2,)]
    runs = grading.sql("SELECT DISTINCT status FROM grading_runs WHERE assignment_id = :a")
    live = grading.sql(
        "SELECT count(*) FROM capability_tokens t JOIN grading_runs r ON r.id = t.run_id "
        "WHERE r.assignment_id = :a AND t.revoked_at IS NULL"
    )
    assert runs == [("finished",)] and live == [(0,)]


def test_c5_review_detail_has_attempts_objective_mark_and_audit_row(grading):
    grading.start()
    grade_id = grading.review()["alice"]["id"]
    detail = grading.client.get(f"/proposed-grades/{grade_id}").json
    assert (detail["total"], detail["max_total"], detail["citations"]) == (3, 5, [])
    open_, objective = detail["criteria"]
    assert (open_["attempt1"], open_["attempt2"], open_["proposed"]) == (2, 2, 2)
    assert open_["feedback"] and open_["objective"] is None
    assert objective["objective"] == {"answer": "b", "expected": "B", "mark": 1}
    assert grade_id in audit_rows(grading.world, "open_review")[0][2]  # BO3


def test_c36_either_attempts_missing_quote_is_shown(grading):
    grading.start()
    key = str(grading.criteria["open"])
    for attempt, quote in ((1, "First  answer."), (2, "Never written.")):
        grading.sql(
            "UPDATE grading_results SET quotes = jsonb_build_object(CAST(:k AS text), "
            "jsonb_build_array(CAST(:q AS text))) WHERE submission_id = :s AND attempt = :n",
            k=key,
            q=quote,
            s=grading.subs["alice"],
            n=attempt,
        )
    detail = grading.client.get(f"/proposed-grades/{grading.review()['alice']['id']}").json
    assert detail["criteria"][0]["quotes"] == [
        {"text": "First  answer.", "found": True},
        {"text": "Never written.", "found": False},
    ]


def test_c36_outlier_needs_more_than_two_standard_deviations(grading):
    grading.start()
    key = str(grading.criteria["open"])
    add = (
        "INSERT INTO proposed_grades (id, submission_id, result_ids, status, flags, final_scores) "
        "VALUES (gen_random_uuid(), :s, '{}', 'released', '{}', "
        "jsonb_build_object(CAST(:k AS text), CAST(:v AS numeric)))"
    )
    for _ in range(6):  # with the two runs' grades: eight at 3 points
        grading.sql(add, s=grading.subs["bob"], k=key, v=3)
    grading.sql(add, s=grading.subs["bob"], k=key, v=0)
    rows = grading.client.get(f"/assignments/{grading.assignment}/proposed-grades").json
    assert [r["total"] for r in rows if "outlier" in r["flags"]] == [0]


def test_c30_paused_course_sends_submissions_to_the_manual_queue(grading):
    flag = "UPDATE course_controls SET agents_paused = :p WHERE course_id = :c"
    course = grading.world.ids["course1"]
    grading.sql(flag, p=True, c=course)
    try:
        reply = grading.start().json
        again = grading.start().json
    finally:
        grading.sql(flag, p=False, c=course)
    assert (reply["submissions"], reply["sent_to_manual_queue"]) == (0, 2)
    assert again["sent_to_manual_queue"] == 0  # not queued twice
    assert grading.handed_over == [] and grading.llm.recorder.calls == []


def test_c30_pause_during_a_run_stops_the_next_model_call(grading, monkeypatch):
    course = grading.world.ids["course1"]
    real = grading.llm.complete

    def pause_after_first(**kwargs):
        grading.sql(
            "UPDATE course_controls SET agents_paused = true WHERE course_id = :c", c=course
        )
        return real(**kwargs)

    monkeypatch.setattr(grading.llm, "complete", pause_after_first)
    try:
        grading.start()
    finally:
        grading.sql("UPDATE course_controls SET agents_paused = false")
    assert len(grading.llm.recorder.calls) == 1
    assert grading.sql("SELECT status FROM grading_runs WHERE assignment_id = :a") == [("paused",)]


@pytest.mark.parametrize(
    ("failure", "code"),
    [(URLError("down"), "internal"), (HTTPError("", 429, "", None, None), "rate_limited")],
)
def test_c5_failed_hand_over_ends_the_run_and_revokes_its_token(
    grading, monkeypatch, failure, code
):
    def fail(*_args):
        raise failure

    monkeypatch.setattr(internal, "_post", fail)
    assert grading.start().error == code
    ended = grading.sql(
        "SELECT r.status, t.revoked_at IS NOT NULL FROM grading_runs r "
        "JOIN capability_tokens t ON t.run_id = r.id WHERE r.assignment_id = :a"
    )
    assert ended == [("failed", True)]


def test_c5_one_active_run_until_its_token_expires(grading):
    add = (
        "INSERT INTO grading_runs (id, assignment_id, started_by, status) "
        "VALUES (gen_random_uuid(), :a, :u, 'running')"
    )
    grading.sql(add, u=grading.world.ids["instructor1"])
    assert grading.start().error == "invalid_request"
    grading.sql(
        "UPDATE grading_runs SET started_at = now() - interval '37 minutes' "
        "WHERE assignment_id = :a"
    )
    assert grading.start().json["submissions"] == 2


def test_c29_only_the_courses_instructors_can_start_or_review(grading):
    grading.start()
    grade_id = grading.review()["alice"]["id"]
    for name in ("alice", "bob", "instructor2"):
        client = make_client(grading.world, name)
        base = f"/assignments/{grading.assignment}"
        assert client.post(f"{base}/grading-runs").error == "not_found"
        assert client.get(f"{base}/proposed-grades").error == "not_found"
        assert client.get(f"/proposed-grades/{grade_id}").error == "not_found"
        text = client.get(f"/submissions/{grading.subs['alice']}/extracted-text")
        assert text.error == "not_found"
