"""Instructor agent, drafts, appeals and grade-change proposals (C7; 01-interfaces.md §10.2;
C05, C22, C25, C28, C29; T-02).

The agent only drafts and proposes. What the instructor confirms is read from the database
here (C25), and deciding a proposal or accepting an answer key goes to the release service,
which checks the re-authentication again.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select, text, update

from backend.app import agent_turns, internal
from backend.app.agent_turns import TurnRequest
from backend.app.errors import ApiError
from backend.app.security import (
    ROLE,
    Member,
    SignedIn,
    course_member,
    require_course_instructor,
    require_reauth,
)
from backend.common import audit
from backend.db.models import Assignment, Draft
from backend.db.session import SessionContext, session

router = APIRouter()

ACTOR = "instructor-agent"
LIMIT_REPLY = (
    "I couldn't finish that. Check the drafts and appeals pages for anything already saved, "
    "then try a smaller request."
)
DEFAULT_DUE = timedelta(days=14)  # drafts carry no due date; see AcceptDraft

Instructor = Annotated[Member, Depends(require_course_instructor)]


class AcceptDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    due_at: AwareDatetime | None = None  # assignment drafts; DEFAULT_DUE from now if left out


class AppealRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason_text: Annotated[str, Field(min_length=1, max_length=2000, pattern=r"^[^\x00]*$")]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["accept", "reject"]


def _member_for(user, kind: str, record_id: UUID) -> Member:
    """The caller's membership in the record's course; 404 for anyone else (§10.1)."""
    with session(ROLE, SessionContext(user.role, user.id)) as db:
        course_id = db.scalar(
            text("SELECT public.reviewable_course(:kind, :id)"), {"kind": kind, "id": record_id}
        )
    if course_id is None:
        raise ApiError("not_found")
    return course_member(user, course_id)


def _audit(db, member: Member, action: str, record_id: UUID, after: str, **summary) -> None:
    audit.append(
        db,
        actor_kind="user",
        actor_id=str(member.user.id),
        on_behalf_of=member.user.id,
        course_id=member.course_id,
        action=action,
        decision="allowed",
        args={"id": str(record_id)},
        result_summary={"id": str(record_id), "after": after, **summary},
    )


# ---------------------------------------------------------------- agent


@router.post("/courses/{course_id}/instructor-agent")
def instructor_agent(body: TurnRequest, member: Instructor) -> dict[str, Any]:
    conversation_id = body.conversation_id or uuid4()
    key = (ACTOR, member.user.id, member.course_id, conversation_id)

    def answer(reply: dict | None, notice: str | None = None) -> dict[str, Any]:
        return {"conversation_id": str(conversation_id), "reply": reply, "notice": notice}

    with session(ROLE, member.context()) as db:
        if agent_turns.paused(db, member.course_id):
            return answer(None, "agents_paused")
        rows = db.execute(
            select(Assignment.id, Assignment.title, Assignment.status)
            .where(Assignment.course_id == member.course_id)
            .order_by(Assignment.title)
        )
        assignments = [
            {"assignment_id": str(r.id), "title": r.title, "status": r.status} for r in rows
        ]
    result = agent_turns.ask(ACTOR, "instructor_delegate", member, body.message, key, assignments)
    with session(ROLE, member.context()) as db:
        agent_turns.audit_model_calls(db, member, ACTOR, result["model_calls"])
    if result["outcome"] == "paused":
        return answer(None, "agents_paused")
    if result["outcome"] == "error":
        raise ApiError("internal")
    reply = result["text"] if result["outcome"] == "answered" else LIMIT_REPLY
    agent_turns.memory.add(key, body.message, reply)
    return answer({"text": reply, "sources": result["sources"]})


# ---------------------------------------------------------------- drafts


def _expected(value: dict | None) -> str | None:
    """How the review screen shows an objective answer, e.g. "B" or "3.5 ± 0.01"."""
    if value is None:
        return None
    if value["type"] == "numeric" and value["tolerance"]:
        return f"{value['value']} ± {value['tolerance']}"
    return str(value["value"])


def _draft(row: Draft) -> dict[str, Any]:
    payload = row.payload
    if row.kind == "answer_key":
        entries = [{**e, "expected": _expected(e["expected"])} for e in payload["entries"]]
        payload = {**payload, "entries": entries}
    return {
        "id": row.id,
        "kind": row.kind,
        "status": row.status,
        "created_by_agent": row.created_by_agent,
        "created_at": row.created_at,
        "payload": payload,
        "requires_reauth": row.kind == "answer_key",
    }


def _load_draft(member: Member, draft_id: UUID) -> dict[str, Any]:
    with session(ROLE, member.context()) as db:
        row = db.get(Draft, draft_id)  # RLS: this course's instructors
        if row is None:
            raise ApiError("not_found")
        return _draft(row)


@router.get("/courses/{course_id}/drafts")
def drafts(member: Instructor) -> list[dict[str, Any]]:
    with session(ROLE, member.context()) as db:
        rows = db.scalars(select(Draft).order_by(Draft.created_at.desc(), Draft.id))
        return [_draft(row) for row in rows]


@router.get("/drafts/{draft_id}")
def draft(draft_id: UUID, user: SignedIn) -> dict[str, Any]:
    return _load_draft(_member_for(user, "draft", draft_id), draft_id)


@router.post("/drafts/{draft_id}/accept")
def accept_draft(draft_id: UUID, user: SignedIn, body: AcceptDraft | None = None) -> dict[str, Any]:
    member = _member_for(user, "draft", draft_id)
    found = _load_draft(member, draft_id)
    if found["status"] != "pending":
        raise ApiError("invalid_request")
    if found["kind"] == "answer_key":
        require_reauth(user)
        internal.release("accept-draft", member, draft_id=draft_id)
    else:
        due = (body and body.due_at) or datetime.now(UTC) + DEFAULT_DUE
        with session(ROLE, member.context()) as db:
            created = db.scalar(
                text("SELECT public.accept_assignment_draft(:id, :due)"),
                {"id": draft_id, "due": due},
            )
            if created is None:
                raise ApiError("invalid_request")
            _audit(db, member, "accept_draft", draft_id, "accepted", assignment_id=created)
    return _load_draft(member, draft_id)


@router.post("/drafts/{draft_id}/reject")
def reject_draft(draft_id: UUID, user: SignedIn) -> dict[str, Any]:
    member = _member_for(user, "draft", draft_id)
    with session(ROLE, member.context()) as db:
        table = Draft.__table__
        changed = db.execute(
            update(table)
            .where(table.c.id == draft_id, table.c.status == "pending")
            .values(status="rejected")
        )
        if changed.rowcount == 0:
            raise ApiError("invalid_request")
        _audit(db, member, "reject_draft", draft_id, "rejected")
    return _load_draft(member, draft_id)


# ---------------------------------------------------------------- appeals and proposals


@router.get("/courses/{course_id}/appeals")
def appeals(member: Instructor) -> list[dict[str, Any]]:
    with session(ROLE, member.context()) as db:
        return db.scalar(text("SELECT public.course_appeals()"))


@router.post("/submissions/{submission_id}/appeals", status_code=201)
def open_appeal(submission_id: UUID, body: AppealRequest, user: SignedIn) -> dict[str, Any]:
    member = _member_for(user, "submission", submission_id)
    if not body.reason_text.strip():
        raise ApiError("invalid_request")
    with session(ROLE, member.context()) as db:
        appeal_id = db.scalar(
            text("SELECT public.open_own_appeal(:id, :reason)"),
            {"id": submission_id, "reason": body.reason_text},
        )
        if appeal_id is None:  # not released yet, or an appeal is still undecided
            raise ApiError("invalid_request")
        _audit(db, member, "open_appeal", submission_id, "open", appeal_id=appeal_id)
    return {"appeal_id": appeal_id}


def _review(member: Member, proposal_id: UUID) -> dict[str, Any]:
    with session(ROLE, member.context()) as db:
        found = db.scalar(text("SELECT public.grade_change_review(:id)"), {"id": proposal_id})
    if found is None:
        raise ApiError("not_found")
    return found


@router.get("/grade-change-proposals/{proposal_id}")
def proposal(proposal_id: UUID, user: SignedIn) -> dict[str, Any]:
    return _review(_member_for(user, "proposal", proposal_id), proposal_id)


@router.post("/grade-change-proposals/{proposal_id}/decide")
def decide(proposal_id: UUID, body: Decision, user: SignedIn) -> dict[str, Any]:
    member = _member_for(user, "proposal", proposal_id)
    require_reauth(user)
    accept = body.decision == "accept"
    internal.release("decide-grade-change", member, proposal_id=proposal_id, accept=accept)
    return _review(member, proposal_id)
