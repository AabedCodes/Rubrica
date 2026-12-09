"""D6, D7 course routes against the real database (C04, C20, C28, C29, R10)."""

import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID

import pytest
from sqlalchemy import text

from backend.app import uploads
from backend.db.session import SessionContext
from backend.ingestion.index_material import index_material
from tests.support.api_clients import make_client
from tests.support.chat import VECTOR
from tests.support.grading import Grading
from tests.support.mcp import audit_rows

PDF = b"%PDF-1.7 synthetic"
SOON = (datetime.now(UTC) + timedelta(days=1)).isoformat()


@pytest.fixture
def course(rubrica_db, monkeypatch, tmp_path):
    """Instructor and student clients, the grading agent and the release service in process."""
    monkeypatch.setattr(uploads, "UPLOADS", tmp_path)
    world = Grading(rubrica_db, monkeypatch, None, {}, {})
    world.teacher = world.client
    world.alice = make_client(rubrica_db, "alice")
    world.base = f"/courses/{rubrica_db.ids['course1']}"
    world.files = tmp_path
    return world


def _published(course, *kinds: str) -> tuple[str, dict[str, str]]:
    """A published assignment with an accepted key for its objective criteria."""
    new = {"title": "Synthetic", "instructions": "Answer.", "due_at": SOON}
    path = f"/assignments/{course.teacher.post(f'{course.base}/assignments', new).json['id']}"
    rows = [{"label": k, "max_points": 4 if k == "open" else 1, "kind": k} for k in kinds]
    saved = course.teacher.request("PUT", f"{path}/rubric", {"criteria": rows}).json
    criteria = {c["kind"]: c["id"] for c in saved["criteria"]}
    course.teacher.reauth()
    if "objective" in criteria:
        course.teacher.request("PUT", f"{path}/answer-key", _key(criteria["objective"], "B"))
        assert course.teacher.post(f"{path}/answer-key/accept").json["status"] == "approved"
    assert course.teacher.post(f"{path}/publish").json["status"] == "published"
    return path, criteria


def _key(criterion: str, value: str) -> dict:
    expected = {"type": "choice", "value": value}
    return {"entries": [{"criterion_id": criterion, "content": "x", "expected": expected}]}


def _submit(client, path: str, body: str = "Synthetic answer.", answers=None, **more):
    form = {"body_text": body, "objective_answers": json.dumps(answers or {}), **more}
    return client.request("POST", f"{path}/submissions", form=form)


def test_d6_assignment_to_released_grade(course):
    path, criteria = _published(course, "open", "objective")
    course.assignment = path.rsplit("/", 1)[1]
    sent = _submit(course.alice, path, answers={criteria["objective"]: "b"})
    assert sent.status == 201
    mine = course.alice.get(f"{path}/my-submission").json
    assert (mine["id"], mine["grade"], mine["file_name"]) == (sent.json["id"], None, None)

    assert course.start().json["submissions"] == 1
    assert course.alice.get(f"{path}/my-submission").json["grade"] is None  # R10
    assert _submit(course.alice, path, "Changed after grading.").error == "invalid_request"
    assert course.approve("alice").status == 200
    grade = course.alice.get(f"{path}/my-submission").json["grade"]
    assert grade["max_total"] == 5 and grade["total"] == sum(c["score"] for c in grade["criteria"])
    assert grade["criteria"][1]["score"] == 1 and grade["criteria"][0]["feedback"]
    assert len(course.emails) == 1
    exported = course.teacher.get(f"{path}/export.csv")
    assert b"alice@example.edu" in exported.body and "csv" in exported.header("content-type")


def test_d6_rubric_is_fixed_once_published(course):
    path, _ = _published(course, "open")
    rows = {"criteria": [{"label": "new", "max_points": 9, "kind": "open"}]}
    assert course.teacher.request("PUT", f"{path}/rubric", rows).error == "invalid_request"
    for bad in (0, 100.5, 0.3, True, "4"):
        rows["criteria"][0]["max_points"] = bad
        assert course.teacher.request("PUT", f"{path}/rubric", rows).error == "invalid_request"
    assert course.teacher.get(path).json["criteria"][0]["max_points"] == 4


def test_c28_publishing_and_accepting_a_key_need_reauth(course):
    path, _ = _published(course, "objective")
    fresh = make_client(course.world, "instructor1")
    for action in ("/publish", "/answer-key/accept"):
        assert fresh.post(path + action).error == "reauth_required"


def test_c20_a_saved_key_changes_nothing_until_accepted(course):
    path, criteria = _published(course, "objective")
    saved = course.teacher.request("PUT", f"{path}/answer-key", _key(criteria["objective"], "C"))
    assert (saved.json["status"], saved.json["entries"][0]["expected"]["value"]) == ("draft", "C")
    keys = "SELECT status, expected ->> 'value' FROM answer_keys WHERE criterion_id = :c ORDER BY 1"
    assert course.sql(keys, c=criteria["objective"]) == [("approved", "B"), ("draft", "C")]
    assert course.teacher.post(f"{path}/answer-key/accept").json["status"] == "approved"
    assert course.sql(keys, c=criteria["objective"]) == [("approved", "C")]
    no_answer = {"entries": [{"criterion_id": criteria["objective"], "content": "x"}]}
    assert course.teacher.request("PUT", f"{path}/answer-key", no_answer).status == 400


def test_d6_submission_rules(course):
    path, criteria = _published(course, "open", "objective")
    assert _submit(course.teacher, path).error == "forbidden"
    assert _submit(course.alice, path, " ").error == "invalid_request"
    assert _submit(course.alice, path, answers={criteria["open"]: "x"}).error == "invalid_request"
    assert _submit(course.alice, path, file=b"not a pdf").error == "invalid_request"
    first = _submit(course.alice, path, "First.", file=PDF).json["id"]
    (stored,) = course.files.iterdir()
    assert stored.read_bytes() == PDF
    assert course.alice.get(f"{path}/my-submission").json["file_name"] == "submission.pdf"
    assert _submit(course.alice, path, "Second.").json["id"] == first
    assert list(course.files.iterdir()) == []
    assert course.alice.get(f"{path}/my-submission").json["body_text"] == "Second."
    course.sql(
        "UPDATE assignments SET due_at = now() - interval '1 second' WHERE id = :i", i=path[13:]
    )
    assert _submit(course.alice, path, "Late.").error == "deadline_passed"


def test_d6_unread_pdf_waits_and_unreadable_pdf_goes_to_the_manual_queue(course):
    path, _ = _published(course, "open")
    course.assignment = path.rsplit("/", 1)[1]
    sub = _submit(course.alice, path, "Typed part.", file=PDF).json["id"]
    assert course.start().json["submissions"] == 0
    with course.world.as_role(
        "rubrica_ingest", SessionContext("system", course_id=course.world.ids["course1"])
    ) as db:
        store = text("SELECT public.store_parsed_submission(:s, :d, 'PDF part.')")
        assert db.scalar(store, {"s": sub, "d": sha256(PDF).hexdigest()})
    graded = course.teacher.get(f"/submissions/{sub}/extracted-text").json["text"]
    assert graded == "Typed part.\n\nPDF part."

    bob = make_client(course.world, "bob")
    unreadable = _submit(bob, path, "", file=PDF).json["id"]
    failed = "UPDATE jobs SET status = 'failed' WHERE payload ->> 'submission_id' = :s"
    course.sql(failed, s=unreadable)
    assert course.start().json["submissions"] == 1  # alice's
    items = course.teacher.get(f"{course.base}/manual-queue").json
    (item,) = [i for i in items if i["submission_id"] == unreadable]
    assert (item["reason_code"], item["student"]["display_name"]) == ("grader_error", "bob")

    (criterion,) = course.teacher.get(path).json["criteria"]
    resolve = f"/manual-queue/{item['id']}/resolve"
    assert course.teacher.post(resolve, {"scores": {criterion["id"]: 9}}).status == 400
    done = course.teacher.post(resolve, {"scores": {criterion["id"]: 2.5}})
    assert done.json["resolved_at"]
    assert bob.get(f"{path}/my-submission").json["grade"]["total"] == 2.5


def test_c04_material_is_read_before_it_is_published(course):
    form = {"title": "Chapter", "source_kind": "third_party", "file": PDF}
    up = course.teacher.request("POST", f"{course.base}/materials", form=form)
    assert (up.status, up.json["status"], up.json["parse_status"]) == (201, "pending", "queued")
    material = f"/materials/{up.json['id']}"
    course.teacher.reauth()
    assert course.teacher.post(f"{material}/publish").error in ("invalid_request", "not_found")
    words = " ".join(f"w{i}" for i in range(700))
    course.world._patch.setenv("DB_ROLE", "rubrica_ingest")
    index_material(
        material_id=UUID(up.json["id"]),
        course_id=course.world.ids["course1"],
        source=PDF,
        result={"text": words, "has_text_layer": True},
        embed=lambda _text: VECTOR,
    )
    shown = course.teacher.get(f"{material}/extracted-text").json["text"].split("\n\n")
    assert [c.split()[0] for c in shown] == ["w0", "w270", "w540"]
    published = course.teacher.post(f"{material}/publish").json
    assert (published["status"], published["parse_status"]) == ("published", "parsed")
    bad = {"title": "X", "source_kind": "student", "file": PDF}
    assert course.teacher.request("POST", f"{course.base}/materials", form=bad).status == 400


def test_t27_students_open_only_published_material_as_the_uploaded_pdf(course):
    """The material viewer (migration 0019): instructors see pending PDFs, students don't."""
    form = {"title": "Slides: week 1", "source_kind": "instructor", "file": PDF}
    up = course.teacher.request("POST", f"{course.base}/materials", form=form).json
    file, library = f"/materials/{up['id']}/file", f"{course.base}/library"

    shown = course.teacher.get(file)
    assert (shown.status, shown.header("content-type"), shown.body) == (200, "application/pdf", PDF)
    assert shown.header("content-security-policy") == "frame-ancestors 'self'"
    assert shown.header("content-disposition") == 'inline; filename="Slides week 1.pdf"'
    assert course.alice.get(file).error == "not_found"  # pending: not even its existence
    assert up["id"] not in str(course.alice.get(library).json)

    course.world._patch.setenv("DB_ROLE", "rubrica_ingest")
    index_material(
        material_id=UUID(up["id"]),
        course_id=course.world.ids["course1"],
        source=PDF,
        result={"text": "Synthetic slide text.", "has_text_layer": True},
        embed=lambda _text: VECTOR,
    )
    course.teacher.reauth()
    assert course.teacher.post(f"/materials/{up['id']}/publish").json["status"] == "published"
    listed = next(m for m in course.alice.get(library).json if m["id"] == up["id"])
    assert (listed["status"], listed["has_file"]) == ("published", True)
    assert course.alice.get(file).body == PDF

    (course.files / up["id"]).write_bytes(b"%PDF-1.7 swapped on the volume")
    assert course.alice.get(file).error == "not_found"  # no longer matches the stored hash
    assert course.teacher.get(f"{course.base}/library").status == 200
    assert course.alice.get(f"/materials/{UUID(int=1)}/file").error == "not_found"


def test_d7_blog(course):
    posts = f"{course.base}/blog/posts"
    post = course.teacher.post(posts, {"body": "Synthetic post"}).json
    comment = course.alice.post(f"/posts/{post['id']}/comments", {"body": "Synthetic comment"}).json
    assert comment["author"]["role"] == "student"
    shown = next(p for p in course.alice.get(posts).json if p["id"] == post["id"])
    assert [c["id"] for c in shown["comments"]] == [comment["id"]]
    assert course.alice.request("DELETE", f"/comments/{comment['id']}").error == "forbidden"
    assert course.teacher.request("DELETE", f"/comments/{comment['id']}").status == 204
    course.alice.post(f"/posts/{post['id']}/comments", {"body": "Another"})
    assert course.teacher.request("DELETE", f"/posts/{post['id']}").status == 204
    assert post["id"] not in str(course.alice.get(posts).json)


def test_c11_audit_view_shows_this_course_and_a_broken_chain(course):
    view = f"{course.base}/audit"
    course.teacher.post(f"{course.base}/blog/posts", {"body": "Synthetic"})
    body = course.teacher.get(view).json
    assert body["chain"]["status"] == "intact" and body["chain"]["rows_checked"] > 0
    newest = body["rows"][0]
    assert (newest["action"], newest["actor_display"]) == ("create_post", "instructor1")
    assert {r["course_id"] for r in body["rows"]} == {str(course.world.ids["course1"])}
    assert "hash" not in newest
    assert audit_rows(course.world, "create_post")
    off = "ALTER TABLE audit_log DISABLE TRIGGER audit_log_append_only"
    change = "UPDATE audit_log SET action = :x WHERE id = :i"
    course.sql(off)
    try:
        course.sql(change, x="changed", i=newest["id"])
        chain = course.teacher.get(view).json["chain"]
        assert (chain["status"], chain["first_broken_row"]) == ("broken", newest["id"])
    finally:
        course.sql(change, x="create_post", i=newest["id"])
        course.sql(off.replace("DISABLE", "ENABLE"))
