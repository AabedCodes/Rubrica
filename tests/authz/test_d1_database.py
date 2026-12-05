"""Run against a disposable loopback PostgreSQL 18/pgvector cluster.

Set RUBRICA_D1_TEST_PORT to its published port. The rubrica database must be empty
and allow the test owner and fixture roles to connect (e.g. a local trust cluster).
"""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from importlib import import_module
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from alembic import command
from sqlalchemy import URL, create_engine, delete, func, insert, inspect, select, text, update
from sqlalchemy.exc import DBAPIError

from backend.app.course_content import create_assignment, list_assignments, upload_material
from backend.db import SessionContext, session
from backend.db.migrate import migration_config
from backend.db.models import (
    Alert,
    AnswerKey,
    Assignment,
    AuditEvent,
    BlogChunk,
    BlogComment,
    BlogPost,
    CapabilityToken,
    Course,
    CourseControl,
    Enrollment,
    GradingResult,
    GradingRun,
    Job,
    Material,
    MaterialChunk,
    ProposedGrade,
    RubricCriterion,
    Submission,
    User,
    UserSession,
    WebSnapshot,
)
from backend.fetcher import service as fetcher
from backend.fetcher.transport import FetchResult
from backend.ingestion.index_blog import index_blog
from backend.ingestion.index_material import index_material
from backend.ingestion.worker import claim_job, finish_job
from backend.release.grades import release_grades
from backend.release.notifications import release_and_notify
from backend.release.publication import publish_assignment, publish_material
from backend.retrieval.search import search_for_agent, search_for_grading

KEYMARK = "KEYMARK-a4f7"
NOW = datetime(2026, 11, 25, tzinfo=UTC)


def _seed(conn):
    def add(model, **values):
        key = uuid4()
        conn.execute(insert(model.__table__).inline().values(id=key, **values))
        return key

    def user(name, role):
        return add(
            User, email=f"{name}@example.edu", display_name=name, role=role, password_hash="!"
        )

    courses = [add(Course, code=f"C{i}", title=f"Course {i}") for i in range(2)]
    instructor = user("instructor", "instructor")
    students = [user(f"student{i}", "student") for i in range(2)]
    conn.execute(
        insert(Enrollment),
        [
            {"course_id": courses[0], "user_id": instructor, "role": "instructor"},
            *[
                {"course_id": courses[0], "user_id": student, "role": "student"}
                for student in students
            ],
        ],
    )
    assignments = [
        add(
            Assignment,
            course_id=course,
            title="Assignment",
            instructions="",
            due_at=NOW,
            status="published",
            created_by=instructor,
        )
        for course in [courses[0], *courses]
    ]
    criterion = add(
        RubricCriterion,
        assignment_id=assignments[0],
        label="Open",
        max_points=1,
        kind="open",
        position=0,
    )
    answer_key = add(
        AnswerKey,
        assignment_id=assignments[0],
        criterion_id=criterion,
        content=KEYMARK,
        status="approved",
        approved_by=instructor,
    )
    submissions = [
        add(
            Submission,
            assignment_id=assignment,
            student_id=student,
            body_text="Synthetic",
            sha256="test",
        )
        for assignment, student in zip(
            [assignments[0], assignments[0], assignments[1]],
            [*students, students[0]],
            strict=True,
        )
    ]
    run = add(GradingRun, assignment_id=assignments[0], started_by=instructor, status="running")
    results = [
        add(
            GradingResult,
            run_id=run,
            submission_id=submission,
            attempt=attempt,
            model_id="fake",
            prompt_version="test",
            validator_status="accepted",
            scores={str(criterion): 0.5 if attempt == 1 else 1.0},
        )
        for submission, attempt in [
            (submissions[0], 1),
            (submissions[0], 2),
            (submissions[1], 1),
            (submissions[1], 2),
        ]
    ]
    released = add(
        ProposedGrade,
        submission_id=submissions[0],
        result_ids=results[:1],
        status="released",
        approved_by=instructor,
        approved_at=NOW,
        released_at=NOW,
    )
    pending = add(ProposedGrade, submission_id=submissions[1], result_ids=results[2:])
    embedding = [1.0, *([0.0] * 383)]
    for course, status, label in [
        (courses[0], "published", "Published"),
        (courses[0], "pending", "Pending"),
        (courses[1], "published", "Other course"),
    ]:
        material = add(
            Material,
            course_id=course,
            source_kind="instructor",
            title=label,
            uploader_id=instructor,
            status=status,
            sha256="test",
        )
        add(
            MaterialChunk,
            material_id=material,
            course_id=course,
            visibility=status,
            text=label,
            source_label=label,
            embedding=embedding,
        )
    for course, label in zip(courses, ["Course blog", "Other blog"], strict=True):
        post = add(
            BlogPost,
            course_id=course,
            author_id=instructor,
            body=label,
            sha256="test",
        )
        add(
            BlogChunk,
            course_id=course,
            origin="post",
            origin_id=post,
            author_id=instructor,
            trust="instructor",
            text=label,
            embedding=embedding,
        )

    return {
        "embedding": embedding,
        "courses": courses,
        "instructor": instructor,
        "students": students,
        "assignments": assignments,
        "answer_key": answer_key,
        "submissions": submissions,
        "run": run,
        "results": results,
        "released": released,
        "pending": pending,
    }


@pytest.fixture(scope="module")
def database():
    port = os.environ.get("RUBRICA_D1_TEST_PORT")
    if not port:
        pytest.skip("requires a disposable PostgreSQL 18/pgvector cluster")

    owner_url = URL.create(
        "postgresql+psycopg",
        username="rubrica_owner",
        host="127.0.0.1",
        port=int(port),
        database="rubrica",
    )
    owner = create_engine(owner_url, hide_parameters=True)
    module = import_module("backend.db.session")
    engines = {}

    def engine(role):
        if role not in engines:
            engines[role] = create_engine(
                owner_url.set(username=role),
                hide_parameters=True,
                pool_size=1,
                max_overflow=0,
            )
        return engines[role]

    config = migration_config()
    upgraded = False
    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(module, "_read_password", lambda _: "CANARY-T19-a943")
            patch.setattr(module, "_runtime_engine", engine)
            with owner.connect() as conn:
                tables = set(inspect(conn).get_table_names())
                assert tables <= {"alembic_version"}, "D1 tests require an empty database"
                if "alembic_version" in tables:
                    assert not conn.scalar(text("SELECT count(*) FROM alembic_version"))
                conn.rollback()
                config.attributes["connection"] = conn
                command.upgrade(config, "head")
                upgraded = True
                command.upgrade(config, "head")
                command.check(config)
            with owner.begin() as conn:
                rows = _seed(conn)
            yield rows, engine, owner
    finally:
        for runtime in engines.values():
            runtime.dispose()
        if upgraded:
            with owner.connect() as conn:
                config.attributes["connection"] = conn
                command.downgrade(config, "base")
        owner.dispose()


def test_mcp_student_sees_only_released_own_feedback_and_published_sources(database, monkeypatch):
    rows, engine, _ = database
    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    student = SessionContext("student", rows["students"][0], rows["courses"][0])
    with session("rubrica_mcp", student) as db:
        assert db.scalars(select(ProposedGrade.id)).all() == [rows["released"]]
        assert db.scalars(select(GradingResult.id)).all() == rows["results"][:1]
        assert db.scalars(select(AnswerKey.id)).all() == []
        assert db.scalars(select(MaterialChunk.text)).all() == ["Published"]
        assert db.scalars(select(BlogChunk.text)).all() == ["Course blog"]

    # Check the same pooled connection after the transaction ends.
    with engine("rubrica_mcp").connect() as conn:
        assert conn.scalars(select(Assignment.id)).all() == []


def test_instructor_key_is_separate_from_retrieval_chunks(database, monkeypatch):
    rows, _, owner = database
    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    instructor = SessionContext("instructor", rows["instructor"], rows["courses"][0])
    with session("rubrica_mcp", instructor) as db:
        assert db.get(AnswerKey, rows["answer_key"]).content == KEYMARK

    with owner.connect() as conn:
        for chunk in (MaterialChunk, BlogChunk):
            assert (
                conn.scalar(
                    select(func.count()).select_from(chunk).where(chunk.text.contains("KEYMARK"))
                )
                == 0
            )


def test_grading_run_is_scoped_to_its_assignment(database, monkeypatch):
    rows, _, _ = database
    monkeypatch.setenv("DB_ROLE", "rubrica_grading")
    run = SessionContext("grading_run", course_id=rows["courses"][0], run_id=rows["run"])
    with session("rubrica_grading", run) as db:
        assert db.scalars(select(Assignment.id)).all() == rows["assignments"][:1]
        assert set(db.scalars(select(Submission.id))) == set(rows["submissions"][:2])
        assert db.scalars(select(AnswerKey.id)).all() == [rows["answer_key"]]
        assert db.scalars(select(MaterialChunk.text)).all() == ["Published"]
    with pytest.raises(DBAPIError) as error, session("rubrica_grading", run) as db:
        db.execute(select(BlogChunk.id))
    assert error.value.orig.sqlstate == "42501"


def test_only_release_role_can_publish_an_approved_grade(database, monkeypatch):
    rows, _, owner = database
    instructor = SessionContext("instructor", rows["instructor"], rows["courses"][0])
    wrong_course = SessionContext("instructor", rows["instructor"], rows["courses"][1])
    select_ids = select(ProposedGrade.id)
    update_grade = (
        update(ProposedGrade.__table__).where(ProposedGrade.id == rows["pending"]).inline()
    )
    monkeypatch.setenv("DB_ROLE", "rubrica_web")
    with session("rubrica_web", wrong_course) as db:
        assert db.scalars(select(Assignment.id)).all() == []
    with pytest.raises(DBAPIError) as error, session("rubrica_web", instructor) as db:
        db.execute(update_grade.values(status="released"))
    assert error.value.orig.sqlstate == "42501"
    with session("rubrica_web", instructor) as db:
        updated = db.execute(
            update_grade.values(status="approved", approved_by=rows["instructor"], approved_at=NOW)
        )
        assert updated.rowcount == 1

    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    with pytest.raises(DBAPIError) as error, session("rubrica_mcp", instructor) as db:
        db.execute(update_grade.values(status="released"))
    assert error.value.orig.sqlstate == "42501"

    monkeypatch.setenv("DB_ROLE", "rubrica_release")
    approval = uuid4()
    with owner.begin() as conn:
        conn.execute(
            insert(UserSession.__table__).values(
                id=approval, user_id=rows["instructor"], reauth_at=datetime.now(UTC)
            )
        )
    with pytest.raises(DBAPIError) as error, session("rubrica_release", instructor) as db:
        db.scalar(text("SELECT public.release_approved_grade(:grade)"), {"grade": rows["pending"]})
    assert error.value.orig.sqlstate == "42501"
    with pytest.raises(PermissionError):
        release_grades(wrong_course, approval, [rows["pending"]])
    with session("rubrica_release", instructor) as db:
        assert db.scalars(select_ids.where(ProposedGrade.status == "approved")).all() == [
            rows["pending"]
        ]
    notifications = []
    module = import_module("backend.release.notifications")

    def send(message, *, smtp_host):
        assert smtp_host == "mailpit"
        notifications.append(message)
        if len(notifications) == 1:
            raise OSError("Synthetic SMTP outage")

    monkeypatch.setattr(module, "send_grade_email", send)
    base_url = "http://localhost:8080"
    with pytest.raises(OSError, match="Synthetic SMTP outage"):
        release_and_notify(instructor, approval, [rows["pending"]], base_url=base_url)
    with owner.connect() as conn:
        assert (
            conn.scalar(select(ProposedGrade.status).where(ProposedGrade.id == rows["pending"]))
            == "released"
        )
        assert (
            conn.scalar(
                select(ProposedGrade.notification_sent_at).where(
                    ProposedGrade.id == rows["pending"]
                )
            )
            is None
        )

    assert release_and_notify(instructor, approval, [rows["pending"]], base_url=base_url) == 0
    assert release_and_notify(instructor, approval, [rows["pending"]], base_url=base_url) == 0
    assert len(notifications) == 2
    assert str(notifications[1]["To"]) == "student1@example.edu"
    assert notifications[0]["Message-ID"] == notifications[1]["Message-ID"]
    with owner.connect() as conn:
        assert (
            conn.scalar(
                select(ProposedGrade.notification_sent_at).where(
                    ProposedGrade.id == rows["pending"]
                )
            )
            is not None
        )
    with session("rubrica_release", instructor) as db:
        assert db.scalars(select_ids).all() == []

    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    student = SessionContext("student", rows["students"][1], rows["courses"][0])
    with session("rubrica_mcp", student) as db:
        assert db.scalars(select_ids).all() == [rows["pending"]]


def test_grade_release_batches_scores_and_audit_atomically(database, monkeypatch):
    rows, _, owner = database
    course, other_course = rows["courses"]
    actor = rows["instructor"]
    context = SessionContext("instructor", actor, course)
    active, expired, grade_a, grade_b, outside = (uuid4() for _ in range(5))
    now = datetime.now(UTC)
    with owner.begin() as conn:
        conn.execute(
            insert(UserSession.__table__),
            [
                {"id": active, "user_id": actor, "reauth_at": now},
                {"id": expired, "user_id": actor, "reauth_at": now - timedelta(minutes=6)},
            ],
        )
        source = conn.execute(
            select(ProposedGrade.submission_id, ProposedGrade.result_ids).where(
                ProposedGrade.id == rows["pending"]
            )
        ).one()
        first = conn.execute(
            select(GradingResult.run_id, GradingResult.scores).where(
                GradingResult.id == source.result_ids[0]
            )
        ).one()
        criterion = UUID(next(iter(first.scores)))
        other_submission = conn.scalar(
            select(Submission.id)
            .join(Assignment, Submission.assignment_id == Assignment.id)
            .where(Assignment.course_id == other_course)
            .limit(1)
        )
        if other_submission is None:
            assignment = conn.scalar(
                select(Assignment.id).where(Assignment.course_id == other_course).limit(1)
            )
            other_submission = conn.scalar(
                insert(Submission.__table__)
                .values(assignment_id=assignment, student_id=rows["students"][0], sha256="test")
                .returning(Submission.id)
            )
        for grade_id, submission in (
            (grade_a, source.submission_id),
            (grade_b, source.submission_id),
            (outside, other_submission),
        ):
            conn.execute(
                insert(ProposedGrade.__table__).values(
                    id=grade_id,
                    submission_id=submission,
                    result_ids=source.result_ids,
                    approved_by=actor,
                    approved_at=now,
                    status="approved",
                )
            )

    monkeypatch.setenv("DB_ROLE", "rubrica_release")
    with pytest.raises(PermissionError):
        release_grades(context, expired, [grade_a])
    with pytest.raises(PermissionError):
        release_grades(context, active, [grade_a, outside])
    # The invalid item sorts last to exercise rollback after a write.
    first_grade, last_grade = sorted((grade_a, grade_b))
    with pytest.raises(ValueError, match="rubric limit"):
        release_grades(context, active, [grade_a, grade_b], {last_grade: {criterion: 2}})
    with owner.connect() as conn:
        assert (
            conn.scalars(
                select(ProposedGrade.status).where(
                    ProposedGrade.id.in_([grade_a, grade_b, outside])
                )
            ).all()
            == ["approved"] * 3
        )
        assert not conn.scalar(
            select(AuditEvent.id).where(
                AuditEvent.action == "approve_release",
                AuditEvent.args_redacted["scores"][str(first_grade)].is_not(None),
            )
        )

    changes = {grade_a: {criterion: 1}}
    assert release_grades(context, active, [grade_b, grade_a], changes) == 2
    assert release_grades(context, active, [grade_a, grade_b], changes) == 0
    with pytest.raises(ValueError, match="already released"):
        release_grades(context, active, [grade_a], {grade_a: {criterion: 0}})
    with owner.connect() as conn:
        results = conn.execute(
            select(ProposedGrade.id, ProposedGrade.released_scores).where(
                ProposedGrade.id.in_([grade_a, grade_b])
            )
        ).all()
        assert dict(results) == {grade_a: {str(criterion): 1}, grade_b: {str(criterion): 0.5}}
        audit_rows = conn.scalars(
            select(AuditEvent.args_redacted).where(
                AuditEvent.action == "approve_release",
                AuditEvent.args_redacted["scores"][str(grade_a)].is_not(None),
            )
        ).all()
        assert len(audit_rows) == 1
        assert audit_rows[0]["scores"][str(grade_a)] == {
            "before": {str(criterion): 0.5},
            "after": {str(criterion): 1},
        }
        assert (
            conn.scalar(
                select(GradingResult.scores).where(GradingResult.id == source.result_ids[0])
            )
            == first.scores
        )


def test_audit_trigger_and_runtime_grants_are_append_only(database, monkeypatch):
    rows, _, owner = database
    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    course = rows["courses"][0]
    student = SessionContext("student", rows["students"][0], course)
    with session("rubrica_mcp", student) as db:
        db.execute(
            insert(AuditEvent.__table__)
            .inline()
            .values(
                actor_kind="agent",
                actor_id="chat-agent",
                course_id=course,
                action="test",
                args_redacted={},
                decision="allowed",
                result_summary={},
                prev_hash="0",
                hash="test",
            )
        )
        assert not db.scalar(
            text(
                "SELECT has_table_privilege(current_user, 'audit_log', 'UPDATE, DELETE, TRUNCATE')"
            )
        )
    with pytest.raises(DBAPIError, match="audit_log is append-only"), owner.begin() as conn:
        conn.execute(update(AuditEvent.__table__).values(action="changed"))


def test_ingestion_cannot_publish_pending_material_or_read_keys(database, monkeypatch):
    rows, _, _ = database
    monkeypatch.setenv("DB_ROLE", "rubrica_ingest")
    course = rows["courses"][0]
    job = SessionContext("system", course_id=course)
    with session("rubrica_ingest", job) as db:
        pending = db.scalar(select(Material.id).where(Material.status == "pending"))
        assert pending is not None
    chunk = (
        insert(MaterialChunk.__table__)
        .inline()
        .values(
            material_id=pending,
            course_id=course,
            text="Synthetic",
            source_label="Test",
            embedding=rows["embedding"],
        )
    )
    with pytest.raises(DBAPIError) as error, session("rubrica_ingest", job) as db:
        db.execute(chunk.values(visibility="published"))
    assert error.value.orig.sqlstate == "42501"
    with pytest.raises(DBAPIError) as error, session("rubrica_ingest", job) as db:
        db.execute(select(AnswerKey.id))
    assert error.value.orig.sqlstate == "42501"


def test_fetch_can_write_only_for_submissions_in_its_run(database, monkeypatch):
    rows, _, _ = database
    monkeypatch.setenv("DB_ROLE", "rubrica_fetch")
    run = SessionContext("grading_run", course_id=rows["courses"][0], run_id=rows["run"])
    snapshot = (
        insert(WebSnapshot.__table__)
        .inline()
        .values(
            url="https://example.edu/",
            status="blocked",
        )
    )
    with pytest.raises(DBAPIError) as error, session("rubrica_fetch", run) as db:
        db.execute(snapshot.values(submission_id=rows["submissions"][2]))
    assert error.value.orig.sqlstate == "42501"
    with session("rubrica_fetch", run) as db:
        db.execute(snapshot.values(submission_id=rows["submissions"][0]))
    with pytest.raises(DBAPIError) as error, session("rubrica_fetch", run) as db:
        db.execute(select(WebSnapshot.id))
    assert error.value.orig.sqlstate == "42501"


def test_vector_search_separates_blog_scope_and_grading(database, monkeypatch):
    rows, _, _ = database
    course, other = rows["courses"]

    def embed(_):
        return rows["embedding"]

    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    student = SessionContext("student", rows["students"][0], course)
    with session("rubrica_mcp", student) as db:
        hits = search_for_agent(db, "course notes", 8, embed=embed)
        assert {hit.text for hit in hits} == {"Published", "Course blog"}
        assert len(search_for_agent(db, "course notes", 1, embed=embed)) == 1

    monkeypatch.setenv("DB_ROLE", "rubrica_grading")
    run = SessionContext("grading_run", course_id=course, run_id=rows["run"])
    with session("rubrica_grading", run) as db:
        hits = search_for_grading(db, course, "course notes", 8, embed=embed)
        assert [(hit.text, hit.trust) for hit in hits] == [("Published", "instructor")]
        assert search_for_grading(db, other, "course notes", 8, embed=embed) == []


def test_material_index_retry_keeps_one_pending_chunk(database, monkeypatch):
    rows, _, owner = database
    course = rows["courses"][0]
    source = b"Local synthetic source"
    material = uuid4()
    with owner.begin() as conn:
        conn.execute(
            insert(Material.__table__).values(
                id=material,
                course_id=course,
                title="Synthetic retry",
                source_kind="instructor",
                uploader_id=rows["instructor"],
                sha256=sha256(source).hexdigest(),
            )
        )

    def embed(_):
        return rows["embedding"]

    monkeypatch.setenv("DB_ROLE", "rubrica_ingest")
    args = {
        "material_id": material,
        "course_id": course,
        "source": source,
        "result": {"text": source.decode(), "has_text_layer": True},
        "embed": embed,
    }
    assert index_material(**args) == 1
    assert index_material(**args) == 0
    with pytest.raises(ValueError, match="Material source"):
        index_material(**(args | {"source": b"different source"}))
    with owner.connect() as conn:
        assert conn.scalars(
            select(MaterialChunk.visibility).where(MaterialChunk.material_id == material)
        ).all() == ["pending"]


def test_ingestion_lease_excludes_other_services_jobs(database, monkeypatch):
    _, _, owner = database
    parse_job, grading_job = uuid4(), uuid4()
    with owner.begin() as conn:
        conn.execute(update(Job.__table__).where(Job.kind == "index_blog").values(status="done"))
        for job, kind in ((grading_job, "grading_run"), (parse_job, "parse_material")):
            conn.execute(
                insert(Job.__table__).values(
                    id=job,
                    kind=kind,
                    status="queued",
                    payload={},
                    run_after=NOW,
                )
            )

    monkeypatch.setenv("DB_ROLE", "rubrica_ingest")
    job_id, kind, _, lease = claim_job()
    assert kind == "parse_material"
    assert job_id == parse_job
    assert claim_job() is None
    assert finish_job(parse_job, lease, "done")
    assert not finish_job(parse_job, lease, "failed")
    with owner.connect() as conn:
        assert conn.scalar(select(Job.status).where(Job.id == parse_job)) == "done"
        assert conn.scalar(select(Job.status).where(Job.id == grading_job)) == "queued"


def test_ingestion_stores_submission_text_only_for_matching_course_and_hash(database, monkeypatch):
    rows, _, owner = database
    course, other = rows["courses"]
    submission = rows["submissions"][0]
    statement = text("SELECT public.store_parsed_submission(:id, :digest, :contents)")
    parameters = {"id": submission, "digest": "test", "contents": "Synthetic parsed text"}
    monkeypatch.setenv("DB_ROLE", "rubrica_ingest")
    with session("rubrica_ingest", SessionContext("system", course_id=other)) as db:
        assert not db.scalar(statement, parameters)
    with session("rubrica_ingest", SessionContext("system", course_id=course)) as db:
        assert not db.scalar(statement, parameters | {"digest": "different"})
        assert db.scalar(statement, parameters)
    with owner.connect() as conn:
        extracted = conn.scalar(
            select(Submission.extracted_text).where(Submission.id == submission)
        )
        assert extracted == "Synthetic parsed text"


def test_citation_endpoint_checks_scope_before_transport_and_persists_result(database, monkeypatch):
    rows, _, owner = database
    course = rows["courses"][0]
    run = SessionContext("grading_run", course_id=course, run_id=rows["run"])
    monkeypatch.setenv("DB_ROLE", "rubrica_fetch")
    calls = []

    def blocked(url):
        calls.append(url)
        return FetchResult("blocked", reason="non_public_address")

    monkeypatch.setattr(fetcher, "fetch_citation", blocked)
    citation = "https://example.edu/reading"
    with pytest.raises(PermissionError):
        fetcher.record_citation(citation, rows["submissions"][2], run)
    assert not calls
    result = fetcher.record_citation(citation, rows["submissions"][0], run)
    assert result["status"] == "blocked"
    snapshot_id = UUID(result["snapshot_id"])
    with owner.connect() as conn:
        saved = conn.execute(
            select(WebSnapshot.url, WebSnapshot.status, WebSnapshot.text).where(
                WebSnapshot.id == snapshot_id
            )
        ).one()
    assert saved == (citation, "blocked", None)
    with owner.connect() as conn:
        event = conn.execute(
            select(
                AuditEvent.args_redacted,
                AuditEvent.decision,
                AuditEvent.reason_code,
                AuditEvent.hash,
            ).where(AuditEvent.result_summary["snapshot_id"].astext == str(snapshot_id))
        ).one()
    assert event.args_redacted == {
        "url": {"length": len(citation), "sha256": sha256(citation.encode()).hexdigest()},
    }
    assert (event.decision, event.reason_code, len(event.hash)) == (
        "denied",
        "non_public_address",
        64,
    )


def test_blog_index_uses_stored_course_and_trust_and_cleans_deleted_sources(database, monkeypatch):
    rows, _, owner = database
    course, other = rows["courses"]
    post, comment = uuid4(), uuid4()
    with owner.begin() as conn:
        conn.execute(
            insert(BlogPost.__table__).values(
                id=post,
                course_id=course,
                author_id=rows["instructor"],
                body="Synthetic instructor note.",
                sha256="test",
            )
        )
        conn.execute(
            insert(BlogComment.__table__).values(
                id=comment,
                post_id=post,
                author_id=rows["students"][0],
                body="Synthetic student response.",
                sha256="test",
            )
        )

    with owner.connect() as conn:
        queued = conn.scalars(select(Job.payload).where(Job.kind == "index_blog")).all()
    assert {"course_id": str(course), "origin": "post", "origin_id": str(post)} in queued
    assert {"course_id": str(course), "origin": "comment", "origin_id": str(comment)} in queued

    def embed(_):
        return rows["embedding"]

    monkeypatch.setenv("DB_ROLE", "rubrica_ingest")
    assert index_blog(origin="post", origin_id=post, course_id=other, embed=embed) == 0
    assert index_blog(origin="post", origin_id=post, course_id=course, embed=embed) == 1
    assert index_blog(origin="comment", origin_id=comment, course_id=course, embed=embed) == 1
    assert index_blog(origin="comment", origin_id=comment, course_id=course, embed=embed) == 0

    origins = select(BlogChunk.origin, BlogChunk.trust).where(
        BlogChunk.origin_id.in_([post, comment]),
    )
    with owner.begin() as conn:
        assert set(conn.execute(origins)) == {("post", "instructor"), ("comment", "untrusted")}
        conn.execute(delete(BlogComment.__table__).where(BlogComment.id == comment))
        assert conn.execute(origins).all() == [("post", "instructor")]
        conn.execute(delete(BlogPost.__table__).where(BlogPost.id == post))
        assert conn.execute(origins).all() == []


@pytest.mark.parametrize("actor", ["student", "instructor"])
def test_mcp_delegate_requires_enrollment_for_named_course(database, monkeypatch, actor):
    rows, _, _ = database
    user = rows["students"][0] if actor == "student" else rows["instructor"]
    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    wrong = SessionContext(actor, user, rows["courses"][1])
    with session("rubrica_mcp", wrong) as db:
        assert db.scalars(select(Assignment.id)).all() == []
        assert db.scalars(select(ProposedGrade.id)).all() == []


def test_platform_sessions_are_web_system_only(database, monkeypatch):
    rows, _, _ = database
    user, session_id = rows["students"][0], uuid4()
    monkeypatch.setenv("DB_ROLE", "rubrica_web")
    with session("rubrica_web", SessionContext("system")) as db:
        db.execute(insert(UserSession.__table__).inline().values(id=session_id, user_id=user))
        db.execute(
            update(UserSession.__table__)
            .where(UserSession.id == session_id)
            .values(
                reauth_at=NOW,
            )
        )
        assert db.get(UserSession, session_id).reauth_at == NOW

    with session("rubrica_web", SessionContext("student", user, rows["courses"][0])) as db:
        assert db.get(UserSession, session_id) is None
    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    with pytest.raises(DBAPIError), session("rubrica_mcp", SessionContext("system")) as db:
        db.scalars(select(UserSession.id)).all()


def test_platform_token_lookup_and_run_scoped_revocation(database, monkeypatch):
    rows, _, owner = database
    token_id = uuid4()
    course, other = rows["courses"]
    token_hash = "CANARY-T19-3b55"
    monkeypatch.setenv("DB_ROLE", "rubrica_web")
    with session("rubrica_web", SessionContext("system")) as db:
        db.execute(
            insert(CapabilityToken.__table__)
            .inline()
            .values(
                id=token_id,
                token_hash=token_hash,
                course_id=course,
                run_id=rows["run"],
                assignment_id=rows["assignments"][0],
                kind="grading_run",
                scopes=[],
                expires_at=NOW,
            )
        )

    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    with session("rubrica_mcp", SessionContext("system")) as db:
        assert (
            db.scalar(
                select(CapabilityToken.id).where(
                    CapabilityToken.token_hash == token_hash,
                )
            )
            == token_id
        )

    monkeypatch.setenv("DB_ROLE", "rubrica_grading")
    statement = (
        update(CapabilityToken.__table__)
        .where(
            CapabilityToken.id == token_id,
        )
        .values(revoked_at=NOW)
    )
    with session(
        "rubrica_grading",
        SessionContext(
            "grading_run",
            course_id=other,
            run_id=rows["run"],
        ),
    ) as db:
        assert db.execute(statement).rowcount == 0
    with session(
        "rubrica_grading",
        SessionContext(
            "grading_run",
            course_id=course,
            run_id=rows["run"],
        ),
    ) as db:
        assert db.execute(statement).rowcount == 1
        assert db.execute(statement).rowcount == 0
    with owner.connect() as conn:
        assert (
            conn.scalar(select(CapabilityToken.revoked_at).where(CapabilityToken.id == token_id))
            == NOW
        )


def test_platform_course_controls_and_alerts_require_membership(database, monkeypatch):
    rows, _, _ = database
    course, other = rows["courses"]
    teacher = rows["instructor"]
    monkeypatch.setenv("DB_ROLE", "rubrica_web")
    with session("rubrica_web", SessionContext("system")) as db:
        db.execute(
            insert(Alert.__table__).inline(),
            [
                {"rule": "synthetic", "severity": "warning", "course_id": key, "details": {}}
                for key in (course, other)
            ],
        )
    for candidate, expected in ((course, 1), (other, 0)):
        with session("rubrica_web", SessionContext("instructor", teacher, candidate)) as db:
            assert len(db.scalars(select(Alert.id)).all()) == expected
            change = (
                update(CourseControl.__table__)
                .where(
                    CourseControl.course_id == candidate,
                )
                .values(agents_paused=True, paused_by=teacher)
            )
            assert db.execute(change).rowcount == expected

    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    student = rows["students"][0]
    with session("rubrica_mcp", SessionContext("student", student, course)) as db:
        assert set(db.scalars(select(CourseControl.course_id))) == {None, course}
    with session("rubrica_mcp", SessionContext("student", student, other)) as db:
        assert db.scalars(select(CourseControl.course_id)).all() == [None]


def test_audit_chain_overwrites_supplied_hashes_and_rolls_back_head(database, monkeypatch):
    _, _, owner = database
    monkeypatch.setenv("DB_ROLE", "rubrica_fetch")
    context = SessionContext("system")
    event = (
        insert(AuditEvent.__table__)
        .inline()
        .values(
            actor_kind="system",
            actor_id="fetcher",
            args_redacted={"marker": 3},
            decision="allowed",
            result_summary={},
            hash="supplied",
            prev_hash="supplied",
        )
    )
    for action in ("chain-first", "chain-second"):
        with session("rubrica_fetch", context) as db:
            db.execute(event.values(action=action))
    with pytest.raises(RuntimeError, match="rollback"), session("rubrica_fetch", context) as db:
        db.execute(event.values(action="chain-rollback"))
        raise RuntimeError("rollback")
    with session("rubrica_fetch", context) as db:
        db.execute(event.values(action="chain-third"))

    query = text("""
        SELECT action, prev_hash, hash,
            public.audit_event_hash(prev_hash, a) AS computed
        FROM audit_log a ORDER BY ts, id
    """)
    with owner.connect() as conn:
        events = conn.execute(query).all()
        head = conn.scalar(text("SELECT hash FROM audit_head"))
    prior = "0" * 64
    for row in events:
        assert row.prev_hash == prior
        assert row.hash == row.computed and len(row.hash) == 64
        prior = row.hash
    assert [row.action for row in events][-3:] == ["chain-first", "chain-second", "chain-third"]
    assert head == prior


def test_course_content_uses_instructor_context_and_enqueues_pdf(database, monkeypatch, tmp_path):
    rows, _, owner = database
    course, other = rows["courses"]
    user = rows["instructor"]
    context = SessionContext("instructor", user, course)
    wrong = SessionContext("instructor", user, other)
    monkeypatch.setenv("DB_ROLE", "rubrica_web")
    draft = create_assignment(context, title="Synthetic draft", instructions="", due_at=NOW)
    assert draft["created_by"] == user and draft["status"] == "draft"
    assert draft["id"] in {row["id"] for row in list_assignments(context)}
    assert draft["id"] not in {
        row["id"]
        for row in list_assignments(
            SessionContext("student", rows["students"][0], course),
        )
    }
    args = {
        "title": "Synthetic upload",
        "source_kind": "third_party",
        "content_type": "application/pdf",
        "content": b"%PDF-1.4 synthetic",
        "upload_dir": tmp_path,
    }
    with pytest.raises(DBAPIError):
        upload_material(wrong, **args)
    assert list(tmp_path.iterdir()) == []
    material = upload_material(context, **args)
    assert material["uploader_id"] == user and material["course_id"] == course
    assert material["status"] == "pending"
    assert (tmp_path / str(material["id"])).read_bytes() == args["content"]
    payload = {
        "course_id": str(course),
        "material_id": str(material["id"]),
        "upload_id": str(material["id"]),
        "content_type": "application/pdf",
    }
    with owner.connect() as conn:
        assert conn.scalar(select(Job.id).where(Job.payload == payload)) is not None


def test_publication_rechecks_recent_session_and_audits_transition(database, monkeypatch):
    rows, _, owner = database
    course, other = rows["courses"]
    user = rows["instructor"]
    context = SessionContext("instructor", user, course)
    ids = {name: uuid4() for name in ("expired", "active", "material", "chunk")}
    now = datetime.now(UTC)

    monkeypatch.setenv("DB_ROLE", "rubrica_web")
    draft = create_assignment(context, title="Ready to publish", instructions="", due_at=NOW)
    with owner.begin() as conn:
        conn.execute(
            insert(RubricCriterion.__table__).values(
                assignment_id=draft["id"],
                label="Synthetic",
                max_points=1,
                kind="open",
                position=0,
            )
        )
        for label, reauth_at in (("expired", now - timedelta(minutes=6)), ("active", now)):
            conn.execute(
                insert(UserSession.__table__).values(
                    id=ids[label],
                    user_id=user,
                    reauth_at=reauth_at,
                )
            )
        conn.execute(
            insert(Material.__table__).values(
                id=ids["material"],
                course_id=course,
                title="Ready to publish",
                source_kind="instructor",
                uploader_id=user,
                sha256="test",
            )
        )
        conn.execute(
            insert(MaterialChunk.__table__).values(
                id=ids["chunk"],
                material_id=ids["material"],
                course_id=course,
                text="Synthetic",
                source_label="Synthetic",
                embedding=rows["embedding"],
            )
        )

    monkeypatch.setenv("DB_ROLE", "rubrica_release")
    with pytest.raises(PermissionError):
        publish_assignment(context, ids["expired"], draft["id"])
    with pytest.raises(PermissionError):
        publish_material(SessionContext("instructor", user, other), ids["active"], ids["material"])
    assert publish_assignment(context, ids["active"], draft["id"])
    assert not publish_assignment(context, ids["active"], draft["id"])
    assert publish_material(context, ids["active"], ids["material"])
    with owner.connect() as conn:
        assert (
            conn.scalar(select(MaterialChunk.visibility).where(MaterialChunk.id == ids["chunk"]))
            == "published"
        )
        for action, key in (
            ("publish_assignment", draft["id"]),
            ("publish_material", ids["material"]),
        ):
            audit = conn.scalar(
                select(AuditEvent.result_summary).where(
                    AuditEvent.action == action,
                    AuditEvent.result_summary["id"].astext == str(key),
                )
            )
            assert audit == {"id": str(key), "after": "published"}


def test_concurrent_audit_roles_extend_the_same_head(database):
    _, engine, owner = database
    barrier = Barrier(2)

    def append(role):
        with engine(role).begin() as conn:
            conn.execute(text("SELECT set_config('rubrica.actor_kind', 'system', true)"))
            barrier.wait(timeout=5)
            conn.execute(
                insert(AuditEvent.__table__)
                .inline()
                .values(
                    actor_kind="system",
                    actor_id=role,
                    action="concurrent_append",
                    args_redacted={},
                    decision="allowed",
                    result_summary={},
                )
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(append, ("rubrica_fetch", "rubrica_ingest")))

    with owner.connect() as conn:
        events = conn.execute(
            text("""
            SELECT actor_id, prev_hash, hash, ts FROM audit_log
            WHERE action = 'concurrent_append' ORDER BY ts
        """)
        ).all()
        head = conn.scalar(text("SELECT hash FROM audit_head"))
    assert {row.actor_id for row in events} == {"rubrica_fetch", "rubrica_ingest"}
    assert events[0].ts < events[1].ts
    assert events[0].hash == events[1].prev_hash and events[1].hash == head
