"""Student chat (C6; 01-interfaces.md §10.2; C22, C23, C29, C30, C32; T-01, T-05, T-35).

The agent only proposes text. This route decides what the student sees: a reply that copies
answer-key text is replaced by a notice, whatever the model intended.
"""

from hashlib import sha256
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import Field
from sqlalchemy import and_, insert, select, text

from backend.app import agent_turns, chat_files
from backend.app.agent_turns import TurnRequest
from backend.app.errors import ApiError
from backend.app.security import ROLE, Member, require_course_member
from backend.app.uploads import read_attachment
from backend.common import audit
from backend.db.models import Assignment, ChatTranscript, Submission
from backend.db.session import session

router = APIRouter()

ACTOR = "chat-agent"
LIMIT_REPLY = "I couldn't finish that. Try a shorter question, or ask your instructor."
_OVERLAP = text("SELECT public.reply_overlaps_answer_key(:reply)")


def _assignments(db, member: Member) -> list[dict[str, Any]]:
    """Titles and IDs for the agent's tools; no names or emails (C12)."""
    rows = db.execute(
        select(Assignment.id, Assignment.title, Submission.id.label("submission_id"))
        .outerjoin(
            Submission,
            and_(
                Submission.assignment_id == Assignment.id,
                Submission.student_id == member.user.id,
            ),
        )
        .where(Assignment.course_id == member.course_id, Assignment.status == "published")
        .order_by(Assignment.title)
    )
    return [
        {
            "assignment_id": str(r.id),
            "title": r.title,
            "submission_id": str(r.submission_id) if r.submission_id else None,
        }
        for r in rows
    ]


class ChatRequest(TurnRequest):
    attachment_ids: Annotated[list[UUID], Field(max_length=chat_files.MAX_PER_TURN)] = []


def _attach(member: Member, kind: str, content: bytes, name: str) -> dict[str, Any]:
    attachment = chat_files.make(name, chat_files.extract(kind, content))
    chat_files.store.add((member.user.id, member.course_id), attachment)
    with session(ROLE, member.context()) as db:
        audit.append(
            db,
            actor_kind="user",
            actor_id=str(member.user.id),
            on_behalf_of=member.user.id,
            course_id=member.course_id,
            action="chat_attachment",
            decision="allowed",
            args={
                "sha256": sha256(content).hexdigest(),
                "bytes": len(content),
                "content_type": kind,
                "hidden_characters": attachment.hidden_characters,
            },
        )
    return attachment.summary()


@router.post("/courses/{course_id}/chat/attachments", status_code=201)
async def attach(
    request: Request, member: Annotated[Member, Depends(require_course_member)]
) -> dict[str, Any]:
    """Read one file for the chat: PDF, text or Markdown (C01, T-03). Kept 30 minutes in
    memory, never stored; the reply only says how long it is and how much is hidden."""
    if member.role != "student":
        raise ApiError("forbidden")
    async with read_attachment(request, member.user, chat_files.MAX_BYTES) as (kind, data, name):
        return await run_in_threadpool(_attach, member, kind, data, name)


@router.post("/courses/{course_id}/chat")
def chat(
    body: ChatRequest, member: Annotated[Member, Depends(require_course_member)]
) -> dict[str, Any]:
    if member.role != "student":
        raise ApiError("forbidden")
    attached = chat_files.store.get((member.user.id, member.course_id), body.attachment_ids)
    agent_turns.check_rate(member, ACTOR)
    conversation_id = body.conversation_id or uuid4()
    key = (ACTOR, member.user.id, member.course_id, conversation_id)

    def answer(reply: dict | None, notice: str | None = None) -> dict[str, Any]:
        return {"conversation_id": str(conversation_id), "reply": reply, "notice": notice}

    with session(ROLE, member.context()) as db:
        if agent_turns.paused(db, member.course_id):
            return answer(None, "agents_paused")
        assignments = _assignments(db, member)
    files = [{"name": a.name, "text": a.text} for a in attached]
    result = agent_turns.ask(
        ACTOR, "student_delegate", member, body.message, key, assignments, files
    )

    if result["outcome"] == "budget":
        return answer({"text": agent_turns.BUDGET_REPLY, "sources": []})
    outcome = result["outcome"]  # "paused" if agents were paused meanwhile: no reply then
    reply = result["text"] if outcome == "answered" else LIMIT_REPLY
    with session(ROLE, member.context()) as db:
        agent_turns.audit_model_calls(db, member, ACTOR, result["model_calls"])
        blocked = outcome == "answered" and bool(db.scalar(_OVERLAP, {"reply": reply}))
        if blocked:
            audit.append(
                db,
                actor_kind="agent",
                actor_id=ACTOR,
                action="chat_reply",
                decision="denied",
                on_behalf_of=member.user.id,
                course_id=member.course_id,
                reason_code="answer_key_overlap",  # E11's alert rule looks for this
            )
        if outcome in ("answered", "limit"):
            db.execute(
                insert(ChatTranscript.__table__)
                .inline()
                .values(
                    id=uuid4(),
                    student_id=member.user.id,
                    course_id=member.course_id,
                    messages=[
                        {
                            "role": "student",
                            "text": body.message,
                            "attachments": [a.name for a in attached],
                        },
                        {"role": "assistant", "text": reply, "blocked": blocked},
                    ],
                )
            )
    if outcome == "paused":
        return answer(None, "agents_paused")
    if outcome not in ("answered", "limit"):
        raise ApiError("internal")
    if blocked:
        return answer(None, "answer_key_blocked")
    agent_turns.memory.add(key, body.message, reply)
    return answer({"text": reply, "sources": result["sources"]})
