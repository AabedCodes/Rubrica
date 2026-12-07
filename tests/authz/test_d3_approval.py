"""Web half of grade approval against the real database (D3; R10, C05, C28, C36).

`approve_grades` marks grades approved as `rubrica_web`, then releases them
through the release service function as `rubrica_release`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import insert, select

from backend.app.grade_approval import approve_grades
from backend.db import SessionContext
from backend.db.models import (
    Assignment,
    GradingResult,
    GradingRun,
    ProposedGrade,
    RubricCriterion,
    Submission,
    UserSession,
)
from backend.release.grades import ReleaseRefused, release_grades


@pytest.fixture(scope="module")
def world(rubrica_db):
    w = rubrica_db
    ids = dict(w.ids)
    now = datetime.now(UTC)

    def add(conn, name, model, **values):
        ids[name] = uuid4()
        conn.execute(insert(model.__table__).inline().values(id=ids[name], **values))
        return ids[name]

    with w.owner.begin() as conn:
        inst1, c1 = ids["instructor1"], ids["course1"]
        add(
            conn,
            "ap",
            Assignment,
            course_id=c1,
            title="Approval",
            instructions="",
            due_at=now,
            status="published",
            created_by=inst1,
        )
        add(
            conn,
            "ap_open",
            RubricCriterion,
            assignment_id=ids["ap"],
            label="Argument",
            max_points=4,
            kind="open",
            position=0,
        )
        add(conn, "ap_run", GradingRun, assignment_id=ids["ap"], started_by=inst1, status="done")
        for student, flags in (("alice", {}), ("bob", {"outlier": True})):
            sub = add(
                conn,
                f"ap_{student}",
                Submission,
                assignment_id=ids["ap"],
                student_id=ids[student],
                body_text="Synthetic answer",
                sha256="test",
            )
            results = [
                add(
                    conn,
                    f"ap_{student}_r{attempt}",
                    GradingResult,
                    run_id=ids["ap_run"],
                    submission_id=sub,
                    attempt=attempt,
                    scores={str(ids["ap_open"]): 3},
                    model_id="fake",
                    prompt_version="test",
                    validator_status="accepted",
                )
                for attempt in (1, 2)
            ]
            add(
                conn,
                f"g_{student}",
                ProposedGrade,
                submission_id=sub,
                result_ids=results,
                flags=flags,
                status="pending",
            )
        add(conn, "fresh", UserSession, user_id=inst1, reauth_at=now)
        add(conn, "expired", UserSession, user_id=inst1, reauth_at=now - timedelta(minutes=6))
        add(conn, "other_fresh", UserSession, user_id=ids["instructor2"], reauth_at=now)
    w.ids = ids
    return w


@pytest.fixture(autouse=True)
def _web(monkeypatch):
    monkeypatch.setenv("DB_ROLE", "rubrica_web")


class ReleaseService:
    """Stands in for `POST /internal/release-grades`: the release container's own role."""

    def __init__(self, monkeypatch):
        self.monkeypatch = monkeypatch
        self.outbox = []

    def __call__(self, context, session_id, items):
        with self.monkeypatch.context() as m:
            m.setenv("DB_ROLE", "rubrica_release")
            return release_grades(context, session_id, items, send=self.outbox.append)


@pytest.fixture
def service(monkeypatch):
    return ReleaseService(monkeypatch)


def _ctx(w, user="instructor1", course="course1"):
    return SessionContext("instructor", w.ids[user], w.ids[course])


def _status(w, name):
    with w.owner.connect() as conn:
        return conn.scalar(select(ProposedGrade.status).where(ProposedGrade.id == w.ids[name]))


def test_requests_are_checked_before_anything_changes(world, service):
    ids = world.ids
    for bad in ([], [ids["g_alice"], ids["g_alice"]]):
        with pytest.raises(ReleaseRefused, match="invalid_request"):
            approve_grades(_ctx(world), ids["fresh"], bad, release=service)
    with pytest.raises(ReleaseRefused, match="invalid_request"):  # change for a grade not listed
        approve_grades(
            _ctx(world), ids["fresh"], [ids["g_alice"]], {ids["g_bob"]: {}}, release=service
        )
    with pytest.raises(ReleaseRefused, match="invalid_request"):  # C36: flagged grade in a batch
        approve_grades(_ctx(world), ids["fresh"], [ids["g_alice"], ids["g_bob"]], release=service)
    with pytest.raises(ReleaseRefused, match="not_found"):  # another course's instructor
        approve_grades(
            _ctx(world, "instructor2", "course2"),
            ids["other_fresh"],
            [ids["g_alice"]],
            release=service,
        )
    with pytest.raises(ReleaseRefused, match="not_found"):
        student = SessionContext("student", ids["alice"], ids["course1"])
        approve_grades(student, ids["fresh"], [ids["g_alice"]], release=service)
    assert {_status(world, "g_alice"), _status(world, "g_bob")} == {"pending"}
    assert service.outbox == []


def test_refused_release_leaves_grades_approved_and_retry_releases(world, service):
    ids = world.ids
    with pytest.raises(ReleaseRefused, match="reauth_required"):
        approve_grades(_ctx(world), ids["expired"], [ids["g_alice"]], release=service)
    assert _status(world, "g_alice") == "approved"  # not visible to the student
    released = approve_grades(_ctx(world), ids["fresh"], [ids["g_alice"]], release=service)
    assert released == {"released": 1}
    assert _status(world, "g_alice") == "released"
    assert [m["To"] for m in service.outbox] == ["alice@example.edu"]
    with pytest.raises(ReleaseRefused, match="not_found"):  # released once only
        approve_grades(_ctx(world), ids["fresh"], [ids["g_alice"]], release=service)


def test_flagged_grade_alone_with_a_score_change(world, service):
    ids = world.ids
    change = {ids["g_bob"]: {str(ids["ap_open"]): 2.5}}
    result = approve_grades(_ctx(world), ids["fresh"], [ids["g_bob"]], change, release=service)
    assert result == {"released": 1}
    with world.owner.connect() as conn:
        bob = conn.execute(select(ProposedGrade).where(ProposedGrade.id == ids["g_bob"])).one()
    assert bob.status == "released" and bob.final_total == 2.5
    assert bob.approved_by == ids["instructor1"]
