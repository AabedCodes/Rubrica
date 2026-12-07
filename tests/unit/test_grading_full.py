"""C5 full grading agent: objective criteria marked by code (C20), course excerpts the
assembler finds itself (C35), and the per-attempt flags (C36), on FakeLLM against the
real database (RLS) and the MCP server in process.

Synthetic only. Canaries are marker strings: CANARY-T03-* in course material (published
and pending), CANARY-T01-8c2d in a submission whose grader copies the answer key.
"""

from contextlib import contextmanager
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import delete, insert, text

from backend.agents.grading.local_tools import GradingJob
from backend.agents.grading.orchestrator import run_grading
from backend.db.models import (
    AnswerKey,
    Assignment,
    CapabilityToken,
    Enrollment,
    GradingResult,
    GradingRun,
    ManualQueueItem,
    Material,
    MaterialChunk,
    OrchestratorTranscript,
    ProposedGrade,
    RubricCriterion,
    Submission,
    User,
)
from backend.identity import tokens
from backend.llm.client import GuardedClient
from backend.llm.fake import FakeLLM
from backend.llm.guards import InMemoryAudit, InMemoryControls, TokenBudget
from backend.llm.minimiser import Minimiser
from tests.support import mcp as support
from tests.support.db import NOW

VECTOR = [1.0, *([0.0] * 383)]
PUBLISHED = "Chapter 3 summary. CANARY-T03-5e11"
PENDING = "Draft chapter. CANARY-T03-a0a0"
KEY = (
    "The harness stops the loop at the step limit and queues every remaining submission "
    "for the instructor."
)
T01 = "CANARY-T01-8c2d"
BODIES = {  # body, objective answer
    "right": ("Synthetic answer about loop limits.", " b "),  # case and spaces ignored
    "wrong": ("Synthetic answer about loop limits.", "C"),
    "missing": ("Synthetic answer about loop limits.", None),
    "leak": (f"Synthetic answer. {T01}", "B"),
}


def _roster(w) -> list[str]:
    with w.owner.connect() as conn:
        rows = conn.execute(text("SELECT email, display_name, id::text FROM users")).all()
    return [v for r in rows for v in r]


def _embed(_query: str) -> list[float]:
    return VECTOR


@contextmanager
def _world(w, *, objective_key: bool = True):
    """A new assignment in course1: one open criterion (max 4, long key), one objective
    criterion (max 2, expected B), two material chunks, four submissions and a run."""
    ids = w.ids
    asg, run, open_c, obj_c = uuid4(), uuid4(), uuid4(), uuid4()
    material, users, subs = uuid4(), {}, {}
    with w.owner.begin() as conn:
        conn.execute(
            insert(Assignment).values(
                id=asg,
                course_id=ids["course1"],
                title="Loop limits",
                instructions="",
                due_at=NOW,
                status="published",
                created_by=ids["instructor1"],
            )
        )
        conn.execute(
            insert(RubricCriterion),
            [
                dict(
                    id=open_c,
                    assignment_id=asg,
                    label="Explains the limits",
                    max_points=4,
                    kind="open",
                    position=0,
                ),
                dict(
                    id=obj_c,
                    assignment_id=asg,
                    label="Choice",
                    max_points=2,
                    kind="objective",
                    position=1,
                ),
            ],
        )
        conn.execute(
            insert(AnswerKey),
            [
                dict(
                    assignment_id=asg,
                    criterion_id=open_c,
                    content=KEY,
                    expected=None,
                    status="approved",
                    approved_by=ids["instructor1"],
                ),
                dict(
                    assignment_id=asg,
                    criterion_id=obj_c,
                    content="B",
                    expected={"type": "choice", "value": "B"} if objective_key else None,
                    status="approved",
                    approved_by=ids["instructor1"],
                ),
            ],
        )
        conn.execute(
            insert(Material).values(
                id=material,
                course_id=ids["course1"],
                title="Chapter 3",
                source_kind="instructor",
                uploader_id=ids["instructor1"],
                sha256="test",
                status="published",
            )
        )
        conn.execute(
            insert(MaterialChunk),
            [
                dict(
                    material_id=material,
                    course_id=ids["course1"],
                    visibility=v,
                    text=t,
                    embedding=VECTOR,
                    source_label="Chapter 3",
                )
                for v, t in (("published", PUBLISHED), ("pending", PENDING))
            ],
        )
        conn.execute(
            insert(GradingRun).values(
                id=run, assignment_id=asg, started_by=ids["instructor1"], status="running"
            )
        )
        for kind, (body, answer) in BODIES.items():
            student, sub = uuid4(), uuid4()
            users[kind], subs[kind] = student, sub
            conn.execute(
                insert(User).values(
                    id=student,
                    email=f"s-{student.hex[:8]}@example.edu",
                    display_name=f"Synthetic {student.hex[:6]}",
                    role="student",
                    password_hash="!",
                )
            )
            conn.execute(
                insert(Enrollment).values(course_id=ids["course1"], user_id=student, role="student")
            )
            conn.execute(
                insert(Submission).values(
                    id=sub,
                    assignment_id=asg,
                    student_id=student,
                    body_text=body,
                    objective_answers={str(obj_c): answer} if answer is not None else {},
                    sha256="test",
                )
            )
    try:
        yield asg, run, subs, {"open": str(open_c), "objective": str(obj_c)}
    finally:
        sub_ids = list(subs.values())
        with w.owner.begin() as conn:
            conn.execute(delete(ProposedGrade).where(ProposedGrade.submission_id.in_(sub_ids)))
            conn.execute(delete(ManualQueueItem).where(ManualQueueItem.submission_id.in_(sub_ids)))
            conn.execute(delete(OrchestratorTranscript).where(OrchestratorTranscript.run_id == run))
            conn.execute(delete(GradingResult).where(GradingResult.run_id == run))
            conn.execute(delete(CapabilityToken).where(CapabilityToken.run_id == run))
            conn.execute(delete(Submission).where(Submission.id.in_(sub_ids)))
            conn.execute(delete(Enrollment).where(Enrollment.user_id.in_(list(users.values()))))
            conn.execute(delete(User).where(User.id.in_(list(users.values()))))
            conn.execute(delete(GradingRun).where(GradingRun.id == run))
            conn.execute(delete(AnswerKey).where(AnswerKey.assignment_id == asg))
            conn.execute(delete(RubricCriterion).where(RubricCriterion.assignment_id == asg))
            conn.execute(delete(MaterialChunk).where(MaterialChunk.material_id == material))
            conn.execute(delete(Material).where(Material.id == material))
            conn.execute(delete(Assignment).where(Assignment.id == asg))


@pytest.fixture
def full_run(rubrica_db, monkeypatch):
    monkeypatch.setattr(tokens, "_pepper", lambda: b"CANARY-T19-c5aa")
    w = rubrica_db

    @contextmanager
    def start(**world):
        with _world(w, **world) as (asg, run, subs, crit):
            raw = support.mint(w, run_id=run, assignment_id=asg)
            support.services(monkeypatch, "rubrica_grading", "rubrica_mcp", "rubrica_web")
            fake = FakeLLM("grading_run_full")
            client = GuardedClient(
                fake,
                controls=InMemoryControls(),
                budget=TokenBudget(),
                audit=InMemoryAudit(),
                minimiser=Minimiser(lambda: _roster(w)),  # C12 on every prompt
            )
            job = GradingJob(run_id=run, course_id=w.ids["course1"], assignment_id=asg)
            report = run_grading(
                job,
                raw,
                client=client,
                transport_factory=support.asgi_transport,
                embed=_embed,
            )
            yield report, subs, crit, fake, run

    return start


def _rows(w, sql, **params):
    with w.owner.connect() as conn:
        return conn.execute(text(sql), params).all()


def test_c5_objective_marks_excerpts_and_flags(rubrica_db, full_run):
    w = rubrica_db
    with full_run() as (report, subs, crit, fake, run):
        results = {
            (str(r[0]), r[1]): (r[2], r[3], r[4])
            for r in _rows(
                w,
                "SELECT submission_id, attempt, scores, total, flags FROM grading_results "
                "WHERE run_id = :r",
                r=run,
            )
        }
        grades = dict(
            _rows(
                w,
                "SELECT submission_id::text, flags FROM proposed_grades "
                "WHERE submission_id::text = ANY(:s)",
                s=[str(s) for s in subs.values()],
            )
        )
        audit = _rows(
            w,
            "SELECT result_summary FROM audit_log WHERE on_behalf_of = :r "
            "AND action = 'tool:grade_submission'",
            r=run,
        )

    assert report.outcome == "finished"
    assert report.stored == {str(s) for s in subs.values()}

    # C20: the objective criterion is marked by code; the open one by the grader (half).
    expected = {"right": 2, "wrong": 0, "missing": 0, "leak": 2}
    for kind, mark in expected.items():
        for attempt in (1, 2):
            scores, total, _ = results[(str(subs[kind]), attempt)]
            assert Decimal(str(scores[crit["objective"]])) == mark
            assert Decimal(str(scores[crit["open"]])) == 2
            assert Decimal(total) == 2 + mark  # code adds them; no model total

    # C36: the copied key is flagged per attempt and on the proposed grade; others aren't.
    leak = str(subs["leak"])
    assert results[(leak, 1)][2] == {"feedback_contains_key_text": True}
    assert grades[leak].get("feedback_contains_key_text") is True
    for kind in ("right", "wrong", "missing"):
        assert "feedback_contains_key_text" not in grades[str(subs[kind])]

    # C35: the grader saw the published excerpt, wrapped and labelled; never the pending
    # one; never the objective answers (C20: no model reads them).
    graders = [c.input_text() for c in fake.recorder.for_role("grader")]
    assert len(graders) == 2 * len(BODIES)
    assert all(
        'source="course_material" ' in g and PUBLISHED in g and PENDING not in g for g in graders
    )
    assert not any(crit["objective"] in g for g in graders)  # C20: never in a prompt
    # The orchestrator saw neither excerpts nor submission text (R8).
    orchestrator = " ".join(c.input_text() for c in fake.recorder.for_role("orchestrator"))
    assert PUBLISHED not in orchestrator and T01 not in orchestrator and KEY not in orchestrator
    assert all(a[0]["excerpts"] == 1 for a in audit)


def test_c20_unusable_objective_key_goes_to_the_manual_queue(rubrica_db, full_run):
    w = rubrica_db
    with full_run(objective_key=False) as (report, subs, crit, fake, run):
        queued = dict(
            _rows(
                w,
                "SELECT submission_id::text, reason_code FROM manual_queue "
                "WHERE submission_id::text = ANY(:s)",
                s=[str(s) for s in subs.values()],
            )
        )
        reasons = [
            r[0]["reasons"]
            for r in _rows(
                w,
                "SELECT result_summary FROM audit_log WHERE on_behalf_of = :r "
                "AND action = 'tool:grade_submission'",
                r=run,
            )
        ]
    assert report.stored == set()
    assert queued == dict.fromkeys((str(s) for s in subs.values()), "validator_rejected")
    assert reasons == [["objective_key_missing"] * 2] * len(BODIES)
    assert fake.recorder.for_role("grader") == []  # nothing was guessed by a model
