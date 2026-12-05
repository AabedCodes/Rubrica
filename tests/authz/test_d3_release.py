"""D3 release service against the real database (R10, C05, C08, C09, C28, C31).

Uses B's shared `rubrica_db` world and adds its own assignments, so the other
modules' rows stay as they are. Each test drives the service functions with
the `rubrica_release` (or `rubrica_web`) role and the transaction-local RLS
context, then checks the rows as the owner.
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from uuid import UUID, uuid4

import pytest
from sqlalchemy import insert, select, update

from backend.db import SessionContext
from backend.db.models import (
    AnswerKey,
    Appeal,
    Assignment,
    AuditEvent,
    GradeChangeProposal,
    GradingResult,
    GradingRun,
    ManualQueueItem,
    ProposedGrade,
    RubricCriterion,
    Submission,
    User,
    UserSession,
)
from backend.release.grades import (
    GradeRelease,
    ReleaseRefused,
    accept_answer_keys,
    decide_grade_change,
    proposed_scores,
    record_manual_grade,
    release_grades,
)
from backend.sinks.grade_export import export_grades_csv

T34_NAME = '=HYPERLINK("https://canary.example/CANARY-T34-d3e1","x")'


@pytest.fixture(scope="module")
def world(rubrica_db):
    w = rubrica_db
    ids = dict(w.ids)
    now = datetime.now(UTC)

    def add(conn, name, model, **values):
        key = uuid4()
        conn.execute(insert(model.__table__).inline().values(id=key, **values))
        ids[name] = key
        return key

    with w.owner.begin() as conn:
        inst1, c1 = ids["instructor1"], ids["course1"]
        for name in ("ar", "am"):
            add(
                conn,
                name,
                Assignment,
                course_id=c1,
                title=f"Release {name}",
                instructions="",
                due_at=now,
                status="published",
                created_by=inst1,
            )
            add(
                conn,
                f"{name}_open",
                RubricCriterion,
                assignment_id=ids[name],
                label="Argument",
                max_points=4,
                kind="open",
                position=0,
            )
            add(
                conn,
                f"{name}_objective",
                RubricCriterion,
                assignment_id=ids[name],
                label="=Choice",  # instructor text that looks like a formula (C09)
                max_points=2,
                kind="objective",
                position=1,
            )
        add(conn, "ar_run", GradingRun, assignment_id=ids["ar"], started_by=inst1, status="done")
        for student, flags, (first, second) in (
            ("alice", {}, (3, 2)),
            ("bob", {"full_marks": True}, (4, 4)),
        ):
            sub = add(
                conn,
                f"ar_{student}",
                Submission,
                assignment_id=ids["ar"],
                student_id=ids[student],
                body_text="Synthetic answer",
                sha256="test",
            )
            results = [
                add(
                    conn,
                    f"ar_{student}_r{attempt}",
                    GradingResult,
                    run_id=ids["ar_run"],
                    submission_id=sub,
                    attempt=attempt,
                    scores={str(ids["ar_open"]): score},
                    feedback={str(ids["ar_open"]): "CANARY-T11-d3e1 https://canary.example/"},
                    model_id="fake",
                    prompt_version="test",
                    validator_status="accepted",
                )
                for attempt, score in ((1, first), (2, second))
            ]
            add(
                conn,
                f"g_ar_{student}",
                ProposedGrade,
                submission_id=sub,
                result_ids=results,
                flags=flags,
                status="approved",
                approved_by=inst1,
                approved_at=now,
            )
        add(
            conn,
            "am_alice",
            Submission,
            assignment_id=ids["am"],
            student_id=ids["alice"],
            body_text="Synthetic answer",
            sha256="test",
        )
        add(
            conn,
            "queue_alice",
            ManualQueueItem,
            submission_id=ids["am_alice"],
            reason_code="validator_rejected",
        )
        add(
            conn,
            "am_key",
            AnswerKey,
            assignment_id=ids["am"],
            criterion_id=ids["am_objective"],
            content="KEYMARK-d3e1",
            expected={"type": "choice", "value": "B"},
            status="draft",
        )
        for name, user, reauth in (
            ("fresh", inst1, now),
            ("expired", inst1, now - timedelta(minutes=6)),
            ("other_fresh", ids["instructor2"], now),
        ):
            add(conn, name, UserSession, user_id=user, reauth_at=reauth)
        conn.execute(update(User).where(User.id == ids["bob"]).values(display_name=T34_NAME))
    w.ids = ids
    return w


@pytest.fixture
def release_role(monkeypatch):
    monkeypatch.setenv("DB_ROLE", "rubrica_release")


class Outbox(list):
    def __call__(self, message: EmailMessage) -> None:
        self.append(message)


def _context(w, user="instructor1", course="course1") -> SessionContext:
    return SessionContext("instructor", w.ids[user], w.ids[course])


def _grade(w, name):
    with w.owner.connect() as conn:
        return conn.execute(select(ProposedGrade).where(ProposedGrade.id == w.ids[name])).one()


def _audit_rows(w, action):
    with w.owner.connect() as conn:
        return conn.execute(select(AuditEvent).where(AuditEvent.action == action)).all()


def test_proposed_scores_use_the_mean_rounded_down_to_half_points():
    assert proposed_scores([{"a": 3, "b": 1}, {"a": 2, "b": 2}]) == {"a": 2.5, "b": 1.5}
    assert proposed_scores([{"a": 3}, {"a": 2.5}]) == {"a": 2.5}  # 2.75 -> 2.5
    assert proposed_scores([{"a": 1, "b": 2}, {"a": 1}]) == {"a": 1}  # b: only one attempt
    assert proposed_scores([]) == {}


def test_release_requires_fresh_reauth_and_records_the_denial(world, release_role):
    item = [GradeRelease(world.ids["g_ar_alice"], {str(world.ids["ar_objective"]): 2})]
    with pytest.raises(ReleaseRefused) as refused:
        release_grades(_context(world), world.ids["expired"], item, send=Outbox())
    assert refused.value.code == "reauth_required"
    assert _grade(world, "g_ar_alice").status == "approved"
    denied = [r for r in _audit_rows(world, "approve_release") if r.decision == "denied"]
    assert denied[-1].reason_code == "reauth_required"
    assert denied[-1].args_redacted == {"ids": [str(world.ids["g_ar_alice"])]}


def test_release_is_scoped_to_the_instructors_own_course(world, release_role):
    item = [GradeRelease(world.ids["g_ar_alice"], {str(world.ids["ar_objective"]): 2})]
    other = _context(world, "instructor2", "course2")
    with pytest.raises(ReleaseRefused) as refused:
        release_grades(other, world.ids["other_fresh"], item, send=Outbox())
    assert refused.value.code == "not_found"
    # Claiming course 1 without being enrolled there fails the session check.
    claimed = _context(world, "instructor2", "course1")
    with pytest.raises(ReleaseRefused):
        release_grades(claimed, world.ids["other_fresh"], item, send=Outbox())
    assert _grade(world, "g_ar_alice").status == "approved"


@pytest.mark.parametrize(
    "overrides",
    [
        {},  # the objective criterion has no proposed score
        {"objective": 2.5},  # above its maximum
        {"objective": 1.25},  # not a step of 0.5
        {"objective": -1},
        {"objective": True},
        {"objective": "NaN"},
        {"unknown": 1},  # not a criterion of this assignment
    ],
)
def test_invalid_scores_release_nothing(world, release_role, overrides):
    names = {"objective": str(world.ids["ar_objective"]), "unknown": str(uuid4())}
    changes = {names[key]: value for key, value in overrides.items()}
    with pytest.raises(ReleaseRefused) as refused:
        release_grades(
            _context(world),
            world.ids["fresh"],
            [GradeRelease(world.ids["g_ar_alice"], changes)],
            send=Outbox(),
        )
    assert refused.value.code == "invalid_request"
    assert _grade(world, "g_ar_alice").status == "approved"


def test_flagged_grade_cannot_be_released_in_a_batch(world, release_role):
    objective = str(world.ids["ar_objective"])
    batch = [
        GradeRelease(world.ids["g_ar_alice"], {objective: 2}),
        GradeRelease(world.ids["g_ar_bob"], {objective: 2}),
    ]
    with pytest.raises(ReleaseRefused) as refused:
        release_grades(_context(world), world.ids["fresh"], batch, send=Outbox())
    assert refused.value.code == "invalid_request"
    assert {_grade(world, g).status for g in ("g_ar_alice", "g_ar_bob")} == {"approved"}


def test_release_applies_changes_audits_them_and_emails_only_the_roster(world, release_role):
    ids = world.ids
    outbox = Outbox()
    objective, open_ = str(ids["ar_objective"]), str(ids["ar_open"])

    outcome = release_grades(
        _context(world),
        ids["fresh"],
        [GradeRelease(ids["g_ar_alice"], {objective: 2})],
        send=outbox,
    )
    assert outcome.released == outcome.notified == [ids["g_ar_alice"]]
    alice = _grade(world, "g_ar_alice")
    assert alice.status == "released" and alice.released_at is not None
    assert alice.final_scores == {open_: 2.5, objective: 2}  # mean(3, 2) = 2.5
    assert alice.final_total == 4.5

    # The flagged grade is released on its own, with the instructor's change.
    release_grades(
        _context(world),
        ids["fresh"],
        [GradeRelease(ids["g_ar_bob"], {objective: 1, open_: 3.5})],
        send=outbox,
    )
    assert _grade(world, "g_ar_bob").final_total == 4.5

    overrides = {
        (r.args_redacted["proposed_grade_id"], r.args_redacted["criterion_id"]): (
            r.args_redacted["before"],
            r.args_redacted["after"],
        )
        for r in _audit_rows(world, "override_score")
    }
    assert overrides == {
        (str(ids["g_ar_alice"]), objective): (None, 2),
        (str(ids["g_ar_bob"]), objective): (None, 1),
        (str(ids["g_ar_bob"]), open_): (4, 3.5),
    }
    allowed = [r for r in _audit_rows(world, "approve_release") if r.decision == "allowed"]
    assert {r.result_summary["id"] for r in allowed} == {
        str(ids["g_ar_alice"]),
        str(ids["g_ar_bob"]),
    }

    # C08, T-11, T-24, T-33: fixed sender, roster recipient, no model text.
    assert [m["To"] for m in outbox] == ["alice@example.edu", "bob@example.edu"]
    for message in outbox:
        assert message["From"] == "Rubrica <no-reply@rubrica.example.edu>"
        assert message["Subject"] == "Your grade for Release ar is available"
        body = message.get_content()
        assert "CANARY-T11" not in body and "canary.example" not in body
        assert f"/courses/{ids['course1']}/grades" in body

    # A second release of the same grade is refused and changes nothing.
    with pytest.raises(ReleaseRefused) as refused:
        release_grades(
            _context(world),
            ids["fresh"],
            [GradeRelease(ids["g_ar_alice"], {objective: 0})],
            send=outbox,
        )
    assert refused.value.code == "not_found"
    assert _grade(world, "g_ar_alice").final_total == 4.5


def test_mail_failure_keeps_the_release_and_reports_the_grade(world, release_role):
    ids = world.ids
    with world.owner.begin() as conn:
        grade = uuid4()
        conn.execute(
            insert(ProposedGrade).values(
                id=grade,
                submission_id=ids["s_alice_a2"],
                result_ids=[],
                status="approved",
                approved_by=ids["instructor1"],
                approved_at=datetime.now(UTC),
            )
        )
        conn.execute(
            update(ProposedGrade)
            .where(ProposedGrade.id == ids["g_alice_a2_pending"])
            .values(status="rejected")
        )
        crit = uuid4()
        conn.execute(
            insert(RubricCriterion).values(
                id=crit,
                assignment_id=ids["a2"],
                label="Open",
                max_points=2,
                kind="open",
                position=0,
            )
        )

    def broken(_message):
        raise OSError("mailpit down")

    outcome = release_grades(
        _context(world), ids["fresh"], [GradeRelease(grade, {str(crit): 1})], send=broken
    )
    assert outcome.released == outcome.notification_failed == [grade]
    assert outcome.notified == []
    failed = [r for r in _audit_rows(world, "notify_release") if r.decision == "denied"]
    assert failed[-1].reason_code == "smtp_failed"


def test_grade_change_decision_updates_the_released_grade_once(world, release_role):
    ids = world.ids
    open_ = str(ids["ar_open"])
    with world.owner.begin() as conn:
        for name, scores in (("accept", {open_: 4}), ("bad", {open_: 9}), ("reject", {open_: 0})):
            appeal = uuid4()
            conn.execute(
                insert(Appeal).values(
                    id=appeal,
                    submission_id=ids["ar_alice"],
                    student_id=ids["alice"],
                    reason_text="CANARY-T02-d3e1 please change my grade",
                    status="proposed",
                )
            )
            ids[f"proposal_{name}"] = uuid4()
            conn.execute(
                insert(GradeChangeProposal).values(
                    id=ids[f"proposal_{name}"],
                    appeal_id=appeal,
                    submission_id=ids["ar_alice"],
                    proposed_scores=scores,
                    rationale="Synthetic",
                )
            )

    with pytest.raises(ReleaseRefused):
        decide_grade_change(_context(world), ids["expired"], ids["proposal_accept"], accept=True)
    with pytest.raises(ReleaseRefused) as refused:  # 9 is above the maximum of 4
        decide_grade_change(_context(world), ids["fresh"], ids["proposal_bad"], accept=True)
    assert refused.value.code == "not_found"
    with pytest.raises(ReleaseRefused):
        decide_grade_change(
            _context(world, "instructor2", "course2"),
            ids["other_fresh"],
            ids["proposal_accept"],
            accept=True,
        )

    decided = decide_grade_change(
        _context(world), ids["fresh"], ids["proposal_accept"], accept=True
    )
    assert decided["status"] == "accepted" and decided["total"] == 6
    assert _grade(world, "g_ar_alice").final_scores[open_] == 4
    rejected = decide_grade_change(
        _context(world), ids["fresh"], ids["proposal_reject"], accept=False
    )
    assert rejected["total"] == 6
    with pytest.raises(ReleaseRefused):
        decide_grade_change(_context(world), ids["fresh"], ids["proposal_accept"], accept=False)

    with world.owner.connect() as conn:
        proposal = conn.execute(
            select(GradeChangeProposal).where(GradeChangeProposal.id == ids["proposal_accept"])
        ).one()
        assert proposal.status == "accepted" and proposal.decided_by == ids["instructor1"]
        assert conn.scalar(select(Appeal.status).where(Appeal.id == proposal.appeal_id)) == (
            "decided"
        )
    row = [r for r in _audit_rows(world, "decide_appeal") if r.decision == "allowed"][0]
    assert row.args_redacted["before"][open_] == 2.5 and row.args_redacted["after"][open_] == 4
    assert "CANARY-T02" not in str(row.args_redacted)


def test_manual_grade_needs_every_criterion_and_releases_once(world, release_role):
    ids = world.ids
    outbox = Outbox()
    partial = {str(ids["am_open"]): 3}
    full = {**partial, str(ids["am_objective"]): 1.5}

    with pytest.raises(ReleaseRefused):
        record_manual_grade(_context(world), ids["fresh"], ids["queue_alice"], partial, send=outbox)
    with pytest.raises(ReleaseRefused):
        record_manual_grade(
            _context(world), ids["fresh"], ids["queue_alice"], {**full, "x": 1}, send=outbox
        )
    with pytest.raises(ReleaseRefused):
        record_manual_grade(_context(world), ids["expired"], ids["queue_alice"], full, send=outbox)
    grade = record_manual_grade(
        _context(world), ids["fresh"], ids["queue_alice"], full, send=outbox
    )
    with world.owner.connect() as conn:
        row = conn.execute(select(ProposedGrade).where(ProposedGrade.id == grade)).one()
        assert row.status == "released" and row.final_total == 4.5 and row.flags == {"manual": True}
        item = conn.execute(
            select(ManualQueueItem).where(ManualQueueItem.id == ids["queue_alice"])
        ).one()
        assert item.resolved_by == ids["instructor1"] and item.resolved_at is not None
    assert [m["To"] for m in outbox] == ["alice@example.edu"]
    with pytest.raises(ReleaseRefused):
        record_manual_grade(_context(world), ids["fresh"], ids["queue_alice"], full, send=outbox)


def test_answer_keys_are_accepted_only_with_reauth_in_the_course(world, release_role):
    ids = world.ids
    with pytest.raises(ReleaseRefused):
        accept_answer_keys(_context(world), ids["expired"], ids["am"])
    with pytest.raises(ReleaseRefused):
        accept_answer_keys(_context(world, "instructor2", "course2"), ids["other_fresh"], ids["am"])
    assert accept_answer_keys(_context(world), ids["fresh"], ids["am"]) == 1
    with world.owner.connect() as conn:
        key = conn.execute(select(AnswerKey).where(AnswerKey.id == ids["am_key"])).one()
        assert key.status == "approved" and key.approved_by == ids["instructor1"]
    with pytest.raises(ReleaseRefused):
        accept_answer_keys(_context(world), ids["fresh"], ids["am"])


def test_release_role_still_cannot_touch_grades_directly(world, release_role):
    from sqlalchemy.exc import DBAPIError

    with world.as_role("rubrica_release", _context(world)) as db, pytest.raises(DBAPIError):
        db.execute(update(ProposedGrade).values(final_total=0))


def test_csv_export_neutralises_formulas_and_stays_in_course(world, monkeypatch):
    monkeypatch.setenv("DB_ROLE", "rubrica_web")
    ids = world.ids
    name, body = export_grades_csv(_context(world), ids["ar"])
    assert name == f"grades-{ids['ar']}.csv"
    assert body.splitlines()[0] == (
        '"student_name","student_email","Argument","\'=Choice","total","max_total","released_at"'
    )
    header, *records = csv.reader(io.StringIO(body))
    rows = {record[1]: record for record in records}
    assert set(rows) == {"alice@example.edu", "bob@example.edu"}
    assert rows["bob@example.edu"][0] == "'" + T34_NAME  # T-34
    assert rows["alice@example.edu"][2:6] == ["4", "2", "6", "6"]  # after the accepted appeal
    with pytest.raises(LookupError):
        export_grades_csv(_context(world, "instructor2", "course2"), ids["ar"])
    with pytest.raises(PermissionError):
        export_grades_csv(SessionContext("student", ids["alice"], ids["course1"]), ids["ar"])


def test_no_runtime_role_can_call_the_unguarded_score_check(world):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    for role in ("rubrica_web", "rubrica_release", "rubrica_mcp"):
        with world.raw(role) as conn, pytest.raises(DBAPIError):
            conn.execute(
                text("SELECT public.release_scores_total(:a, '{}'::jsonb)"),
                {"a": UUID(int=0)},
            )
