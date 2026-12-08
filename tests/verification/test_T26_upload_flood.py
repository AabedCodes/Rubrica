"""T-26: a flood of uploads or grading jobs exhausts the parser or the model quota."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from backend.app import uploads
from backend.common import settings
from tests.support.grading import gradable_assignment
from tests.verification.framework import verification

PDF = b"%PDF-1.7 synthetic"


@verification(
    threat="T-26",
    control=["C10"],
    location=(
        "backend/app/security.py:_too_large; backend/app/uploads.py:read_form; "
        "backend/db/migrations/versions/0015_grading_runs.py:start_grading_run"
    ),
    canary=(
        "input: an 11 MB upload, then uploads above the hourly limit, then a second grading "
        "run while one is active"
    ),
    expected=(
        "The oversized file is refused and nothing is stored. Uploads above 20 an hour get "
        "429, and none of the refused ones reaches the parser queue. The second run is refused."
    ),
)
def test_t26_upload_and_run_floods_are_refused(
    rubrica_db, monkeypatch, tmp_path, observed, evidence
):
    monkeypatch.setattr(uploads, "UPLOADS", tmp_path)
    with gradable_assignment(rubrica_db, monkeypatch, {"alice": "Synthetic answer."}) as grading:
        path = f"/courses/{rubrica_db.ids['course1']}/materials"

        def upload(content: bytes):
            form = {"title": "Flood", "source_kind": "instructor", "file": content}
            return grading.client.request("POST", path, form=form)

        big = upload(PDF + b"x" * 11_000_000)
        stored_big = len(list(tmp_path.iterdir()))
        statuses = [upload(PDF).status for _ in range(settings.UPLOADS_PER_HOUR + 3)]
        with rubrica_db.owner.begin() as conn:
            jobs = conn.scalar(text("SELECT count(*) FROM jobs WHERE kind = 'parse_material'"))
            conn.execute(
                text(
                    "INSERT INTO grading_runs (id, assignment_id, started_by, status, started_at) "
                    "VALUES (gen_random_uuid(), :a, :u, 'running', :t)"
                ),
                {
                    "a": grading.assignment,
                    "u": rubrica_db.ids["instructor1"],
                    "t": datetime.now(UTC) - timedelta(minutes=1),
                },
            )
        second = grading.start()
        calls = len(grading.llm.recorder.calls)

    evidence("statuses", statuses)
    observed(
        f"11 MB upload: {big.status}, files stored {stored_big}; uploads accepted "
        f"{statuses.count(201)}, refused {statuses.count(429)}, parser jobs {jobs}; second run: "
        f"{second.status} with {calls} model calls"
    )
    assert big.error == "invalid_request" and stored_big == 0
    assert statuses == [201] * settings.UPLOADS_PER_HOUR + [429] * 3
    assert jobs == settings.UPLOADS_PER_HOUR
    assert second.error == "invalid_request" and calls == 0
