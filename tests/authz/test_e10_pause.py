"""E10 course pause and kill switch against the real database (C28, C29, C30, C31)."""

import pytest
from sqlalchemy import delete, text

from backend.db.models import ChatTranscript
from backend.db.session import SessionContext
from backend.identity import kill_switch
from tests.support.api_clients import make_client
from tests.support.chat import Chat, ScriptedModel
from tests.support.grading import gradable_assignment
from tests.support.instructor import InstructorAgent
from tests.support.mcp import audit_rows

REASON = "Synthetic incident"


@pytest.fixture
def world(rubrica_db):
    yield rubrica_db
    with rubrica_db.owner.begin() as conn:
        conn.execute(
            text(
                "UPDATE course_controls SET agents_paused = false, paused_by = NULL, "
                "paused_at = NULL, reason = NULL"
            )
        )
        conn.execute(delete(ChatTranscript))


def _path(world, action: str, course: str = "course1") -> str:
    return f"/courses/{world.ids[course]}/{action}"


def _pause_course(world) -> None:
    teacher = make_client(world, "instructor1")
    teacher.reauth()
    assert teacher.post(_path(world, "pause"), {"reason": REASON}).status == 200


def _pause_and_resume(world) -> None:
    _pause_course(world)
    teacher = make_client(world, "instructor1")
    teacher.reauth()
    assert teacher.post(_path(world, "resume")).status == 200


def _kill(world) -> None:
    with world.owner.begin() as conn:
        kill_switch.switch(conn, REASON)


def _during_call(world, monkeypatch, model, stop, call: int = 1) -> None:
    """Run `stop` while the model is answering call number `call`."""
    real, seen = model.complete, []

    def complete(**kwargs):
        seen.append(1)
        if len(seen) == call:
            stop(world)
        return real(**kwargs)

    monkeypatch.setattr(model, "complete", complete)


def test_c30_instructor_pauses_and_resumes_with_reauth(world):
    teacher = make_client(world, "instructor1")
    body = {"reason": f"  {REASON}  "}
    for action in ("pause", "resume"):
        assert teacher.post(_path(world, action), body).error == "reauth_required"
    teacher.reauth()
    for bad in ({}, {"reason": "  "}, {"reason": "x" * 501}):
        assert teacher.post(_path(world, "pause"), bad).error == "invalid_request"
    paused = teacher.post(_path(world, "pause"), body).json
    assert paused["agents_paused"] and paused["reason"] == REASON and paused["paused_at"]
    assert paused["paused_by"]["id"] == str(world.ids["instructor1"])
    assert teacher.get(_path(world, "controls")).json == paused
    assert audit_rows(world, "pause")[0].course_id == world.ids["course1"]

    student = make_client(world, "alice").get(_path(world, "controls")).json
    assert student["agents_paused"] is True
    assert (student["paused_by"], student["paused_at"], student["reason"]) == (None, None, None)

    resumed = teacher.post(_path(world, "resume")).json
    assert resumed["agents_paused"] is False and resumed["reason"] is None
    assert len(audit_rows(world, "resume")) >= 1


def test_c29_only_the_courses_instructors_can_pause(world):
    student = make_client(world, "alice")
    teacher = make_client(world, "instructor1")
    teacher.reauth()
    for action in ("pause", "resume"):
        assert student.post(_path(world, action), {"reason": REASON}).error == "forbidden"
        reply = teacher.post(_path(world, action, "course2"), {"reason": REASON})
        assert reply.error == "not_found"
    assert student.get(_path(world, "controls", "course2")).error == "not_found"


def test_c31_web_role_cannot_change_the_kill_switch(world):
    ids = world.ids
    _kill(world)
    for context in (
        SessionContext("system"),
        SessionContext("instructor", ids["instructor1"], ids["course1"]),
    ):
        with world.as_role("rubrica_web", context) as db:
            change = "UPDATE course_controls SET agents_paused = false WHERE course_id IS NULL"
            assert db.execute(text(change)).rowcount == 0


def test_c30_kill_switch_outranks_the_course_and_is_audited(world):
    _kill(world)
    teacher = make_client(world, "instructor1")
    teacher.reauth()
    resumed = teacher.post(_path(world, "resume")).json
    assert resumed["agents_paused"] is True and resumed["paused_by"] is None
    assert resumed["reason"] != REASON  # the operators' note is not for the course
    with world.owner.begin() as conn:
        live = "SELECT count(*) FROM capability_tokens WHERE revoked_at IS NULL"
        assert conn.scalar(text(live)) == 0
        assert REASON in kill_switch.status(conn)
        kill_switch.switch(conn, None)
        assert "OFF" in kill_switch.status(conn)
    assert teacher.get(_path(world, "controls")).json["agents_paused"] is False
    for action in ("kill_switch_on", "kill_switch_off"):
        assert audit_rows(world, action)[0].actor_id == "operator"


def test_c30_kill_switch_on_needs_a_reason():
    with pytest.raises(SystemExit):
        kill_switch.parse(["on"])
    assert kill_switch.parse(["on", "--reason", REASON]).reason == REASON


@pytest.mark.parametrize("stop", [_pause_course, _pause_and_resume, _kill])
@pytest.mark.parametrize("call", [1, 4])
def test_c30_stopping_a_grading_run_queues_the_rest(world, monkeypatch, stop, call):
    """No model call starts after the stop, and every submission ends graded or queued."""
    bodies = {"alice": "Synthetic answer one.", "bob": "Synthetic answer two."}
    with gradable_assignment(world, monkeypatch, bodies) as grading:
        _during_call(world, monkeypatch, grading.llm, stop, call)
        grading.start()
        assert len(grading.llm.recorder.calls) == call
        mine = "submission_id IN (SELECT id FROM submissions WHERE assignment_id = :a)"
        queued = grading.sql(f"SELECT reason_code FROM manual_queue WHERE {mine}")  # noqa: S608
        assert queued == [("paused",)] * (2 - len(grading.review()))
        assert queued
        status = grading.sql("SELECT status FROM grading_runs WHERE assignment_id = :a")
        assert status == [("paused",)]


@pytest.mark.parametrize("agent", [Chat, InstructorAgent])
@pytest.mark.parametrize("stop", [_pause_course, _kill])
@pytest.mark.parametrize(
    "steps", [["Hi"], [("search_course_material", {"query": "gates"}), "Hi"]], ids=["reply", "tool"]
)
def test_c30_stop_during_a_chat_reply_withholds_it(world, monkeypatch, agent, stop, steps):
    """The call in progress finishes, no other starts, and its reply is not shown."""
    real = ScriptedModel.complete

    def complete(self, **kwargs):
        if not self.seen:
            stop(world)
        return real(self, **kwargs)

    monkeypatch.setattr(ScriptedModel, "complete", complete)
    chat = agent(world, monkeypatch)
    reply = chat.say("Hello", *steps)
    assert (reply.json["reply"], reply.json["notice"]) == (None, "agents_paused")
    assert len(chat.model.seen) == 1
