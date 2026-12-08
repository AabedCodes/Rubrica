"""Assignments, rubrics, answer keys and submissions (D6; 01-interfaces.md §10.2; C20, C28,
C29, C36; T-01, T-26, T-27). Publishing and accepting a key go through the release service.
"""

import json
from hashlib import sha256
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictFloat,
    StrictInt,
    TypeAdapter,
    ValidationError,
)
from sqlalchemy import text

from backend.app import course_content, internal, uploads
from backend.app.errors import ApiError
from backend.app.records import content_instructor, content_member
from backend.app.security import (
    ROLE,
    Member,
    SignedIn,
    require_course_instructor,
    require_course_member,
    require_reauth,
)
from backend.app.uploads import read_form
from backend.common import audit
from backend.db.session import session
from backend.identity.sessions import CurrentUser
from backend.release.grades import proposed_scores
from backend.sinks.text_policy import clean_model_text

router = APIRouter()

MAX_ANSWER_CHARS = 50_000

Reauthenticated = Annotated[CurrentUser, Depends(require_reauth)]
Score = StrictInt | StrictFloat
Line = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[^\x00]*[^\s\x00][^\x00]*$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class NewAssignment(Strict):
    title: Line
    instructions: Annotated[str, Field(max_length=20_000, pattern=r"^[^\x00]*$")]
    due_at: AwareDatetime


class CriterionInput(Strict):
    label: Line
    max_points: Annotated[Score, Field(gt=0, le=100, multiple_of=0.5)]
    kind: Literal["objective", "open"]


class Rubric(Strict):
    criteria: Annotated[list[CriterionInput], Field(min_length=1, max_length=30)]


class Choice(Strict):
    type: Literal["choice"]
    value: Line


class Numeric(Strict):
    type: Literal["numeric"]
    value: Score
    tolerance: Annotated[Score, Field(ge=0)] = 0


class KeyEntry(Strict):
    criterion_id: UUID
    content: Annotated[str, Field(max_length=5000, pattern=r"^[^\x00]*$")]
    expected: Annotated[Choice | Numeric, Field(discriminator="type")] | None = None


class Key(Strict):
    entries: Annotated[list[KeyEntry], Field(min_length=1, max_length=30)]


_ANSWERS = TypeAdapter(
    dict[UUID, Annotated[str, Field(max_length=200, pattern=r"^[^\x00]*$")]],
)


def log(db, member: Member, action: str, record_id: UUID, **summary) -> None:
    audit.append(
        db,
        actor_kind="user",
        actor_id=str(member.user.id),
        on_behalf_of=member.user.id,
        course_id=member.course_id,
        action=action,
        decision="allowed",
        args={"id": record_id},
        result_summary=summary,
    )


def _detail(member: Member, assignment_id: UUID) -> dict[str, Any]:
    with session(ROLE, member.context()) as db:
        found = db.scalar(text("SELECT public.assignment_detail(:id)"), {"id": assignment_id})
    if found is None:
        raise ApiError("not_found")
    return found


# ---------------------------------------------------------------- assignments


@router.get("/courses/{course_id}/assignments")
def list_assignments(
    member: Annotated[Member, Depends(require_course_member)],
) -> list[dict[str, Any]]:
    return course_content.list_assignments(member.context())  # RLS hides drafts from students


@router.post("/courses/{course_id}/assignments", status_code=201)
def create_assignment(
    body: NewAssignment, member: Annotated[Member, Depends(require_course_instructor)]
) -> dict[str, Any]:
    created = course_content.create_assignment(member.context(), **dict(body))
    with session(ROLE, member.context()) as db:
        log(db, member, "create_assignment", created["id"], after="draft")
    return _detail(member, created["id"])


@router.get("/assignments/{assignment_id}")
def get_assignment(assignment_id: UUID, user: SignedIn) -> dict[str, Any]:
    return _detail(content_member(user, "assignment", assignment_id), assignment_id)


@router.put("/assignments/{assignment_id}/rubric")
def put_rubric(assignment_id: UUID, body: Rubric, user: SignedIn) -> dict[str, Any]:
    member = content_instructor(user, "assignment", assignment_id)
    with session(ROLE, member.context()) as db:
        saved = db.scalar(
            text("SELECT public.save_rubric(:id, CAST(:rows AS jsonb))"),
            {"id": assignment_id, "rows": json.dumps(body.model_dump()["criteria"])},
        )
        if not saved:  # already published
            raise ApiError("invalid_request")
        log(db, member, "save_rubric", assignment_id, criteria=len(body.criteria))
    return _detail(member, assignment_id)


@router.post("/assignments/{assignment_id}/publish")
def publish(assignment_id: UUID, user: Reauthenticated) -> dict[str, Any]:
    member = content_instructor(user, "assignment", assignment_id)
    found = _detail(member, assignment_id)
    if found["status"] != "draft" or not found["criteria"]:
        raise ApiError("invalid_request")
    internal.release("publish-assignment", member, assignment_id=assignment_id)
    return _detail(member, assignment_id)


# ---------------------------------------------------------------- answer keys (T-01)


def _key(member: Member, assignment_id: UUID) -> dict[str, Any]:
    with session(ROLE, member.context()) as db:
        found = db.scalar(text("SELECT public.answer_key_detail(:id)"), {"id": assignment_id})
    if found is None:
        raise ApiError("not_found")
    return found


@router.get("/assignments/{assignment_id}/answer-key")
def get_answer_key(assignment_id: UUID, user: SignedIn) -> dict[str, Any]:
    return _key(content_instructor(user, "assignment", assignment_id), assignment_id)


@router.put("/assignments/{assignment_id}/answer-key")
def put_answer_key(assignment_id: UUID, body: Key, user: SignedIn) -> dict[str, Any]:
    """Saved as a draft; the approved key stays in use until the draft is accepted."""
    member = content_instructor(user, "assignment", assignment_id)
    kinds = {UUID(c["id"]): c["kind"] for c in _detail(member, assignment_id)["criteria"]}
    entries = {e.criterion_id: e for e in body.entries}
    objective = {c for c, kind in kinds.items() if kind == "objective"}
    with_answer = {c for c, e in entries.items() if e.expected is not None}
    if len(entries) < len(body.entries) or not entries.keys() <= kinds.keys():
        raise ApiError("invalid_request")
    if with_answer != objective:  # every objective criterion, and no open one
        raise ApiError("invalid_request")
    with session(ROLE, member.context()) as db:
        db.execute(
            text("SELECT public.save_answer_key(:id, CAST(:rows AS jsonb))"),
            {"id": assignment_id, "rows": json.dumps(body.model_dump(mode="json")["entries"])},
        )
        log(db, member, "save_answer_key", assignment_id, keys=len(entries), after="draft")
    return _key(member, assignment_id)


@router.post("/assignments/{assignment_id}/answer-key/accept")
def accept_answer_key(assignment_id: UUID, user: Reauthenticated) -> dict[str, Any]:
    member = content_instructor(user, "assignment", assignment_id)
    internal.release("accept-answer-keys", member, assignment_id=assignment_id)
    return _key(member, assignment_id)


# ---------------------------------------------------------------- submissions


def _store(member: Member, assignment_id: UUID, fields: dict, pdf: bytes | None) -> dict[str, Any]:
    try:
        body, answers = fields["body_text"], _ANSWERS.validate_json(fields["objective_answers"])
    except (KeyError, ValidationError):
        raise ApiError("invalid_request") from None
    answers = {str(k): v for k, v in answers.items() if v.strip()}
    if len(body) > MAX_ANSWER_CHARS or "\x00" in body:
        raise ApiError("invalid_request")
    if not (body.strip() or answers or pdf):
        raise ApiError("invalid_request")
    upload = uuid4() if pdf else None
    with session(ROLE, member.context()) as db:
        saved = db.scalar(
            text("SELECT public.submit_work(:id, :body, CAST(:answers AS jsonb), :file, :sha)"),
            {
                "id": assignment_id,
                "body": body,
                "answers": json.dumps(answers),
                "file": upload,
                "sha": sha256(pdf or body.encode()).hexdigest(),
            },
        )
        if "error" in saved:
            raise ApiError(saved["error"])
        log(db, member, "submit", assignment_id, submission_id=saved["id"], file=bool(pdf))
        if upload:  # before the commit that makes the parser job visible
            (uploads.UPLOADS / str(upload)).write_bytes(pdf)
    if saved["old_file"]:
        (uploads.UPLOADS / str(UUID(saved["old_file"]))).unlink(missing_ok=True)
    return {"id": saved["id"]}


@router.post("/assignments/{assignment_id}/submissions", status_code=201)
async def submit(assignment_id: UUID, request: Request, user: SignedIn) -> dict[str, Any]:
    member = await run_in_threadpool(content_member, user, "assignment", assignment_id)
    if member.role != "student":
        raise ApiError("forbidden")
    async with read_form(request, user) as (fields, pdf):
        return await run_in_threadpool(_store, member, assignment_id, fields, pdf)


def _clean(value: object) -> str | None:
    return clean_model_text(value) if isinstance(value, str) else None


def _grade(found: dict) -> dict[str, Any] | None:
    released = found["released"]
    if released is None:
        return None
    results = released["results"]
    attempts = [r["scores"] for r in results if isinstance(r["scores"], dict)]
    scores = released["final_scores"] or proposed_scores(attempts)
    feedback = (results[0]["feedback"] if results else None) or {}
    if not isinstance(feedback, dict):
        feedback = {}
    criteria = [
        {
            **c,
            "score": float(scores.get(c["criterion_id"], 0)),
            # C07 server half (T-09): model-written text loses images and raw HTML
            # before it leaves the server; the browser's SafeMarkdown is the second layer.
            "feedback": _clean(feedback.get(c["criterion_id"])),
        }
        for c in found["criteria"] or []
    ]
    return {
        "total": sum(c["score"] for c in criteria),
        "max_total": sum(c["max_points"] for c in criteria),
        "released_at": released["released_at"],
        "criteria": criteria,
    }


@router.get("/assignments/{assignment_id}/my-submission")
def my_submission(assignment_id: UUID, user: SignedIn) -> dict[str, Any]:
    member = content_member(user, "assignment", assignment_id)
    if member.role != "student":
        raise ApiError("forbidden")
    with session(ROLE, member.context()) as db:
        found = db.scalar(text("SELECT public.my_submission(:id)"), {"id": assignment_id})
    if found is None:
        raise ApiError("not_found")
    return {
        "id": found["id"],
        "submitted_at": found["submitted_at"],
        "body_text": found["body_text"],
        "objective_answers": found["objective_answers"],
        "file_name": "submission.pdf" if found["has_file"] else None,  # real names aren't kept
        "grade": _grade(found),
    }
