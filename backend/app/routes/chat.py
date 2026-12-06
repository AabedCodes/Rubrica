"""Student chat (C6; 01-interfaces.md §10.2; C22, C23, C29, C30, C32; T-01, T-05, T-35).

The agent only proposes text. This route decides what the student sees: a reply that copies
answer-key text is replaced by a notice, whatever the model intended.

The recent conversation is kept in this process's memory, never read back from
chat_transcripts (C22), and holds only replies the student was shown.
"""

import logging
from threading import BoundedSemaphore, Lock
from time import monotonic
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, insert, or_, select, text

from backend.app import chat_agent
from backend.app.errors import ApiError
from backend.app.security import ROLE, Member, require_course_member
from backend.common import audit
from backend.db.models import Assignment, ChatTranscript, CourseControl, Submission
from backend.db.session import SessionContext, session
from backend.identity import tokens

log = logging.getLogger("rubrica.web")
router = APIRouter()

ACTOR = "chat-agent"
MEMORY_SECONDS = 30 * 60
MEMORY_MESSAGES = 12  # the last 6 exchanges
LIMIT_REPLY = "I couldn't finish that. Try a shorter question, or ask your instructor."
_OVERLAP = text("SELECT public.reply_overlaps_answer_key(:reply)")
# Each turn holds a worker thread while the model answers; the rest of the app needs some too.
_slots = BoundedSemaphore(8)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[str, Field(min_length=1, max_length=4000, pattern=r"^[^\x00]+$")]
    conversation_id: UUID | None = None


class Memory:
    """Recent messages per (student, course, conversation)."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._items: dict[tuple[UUID, UUID, UUID], tuple[float, list[dict]]] = {}

    def get(self, key: tuple[UUID, UUID, UUID]) -> list[dict]:
        now = monotonic()
        with self._lock:
            self._items = {k: v for k, v in self._items.items() if v[0] > now}
            return list(self._items.get(key, (0, []))[1])

    def add(self, key: tuple[UUID, UUID, UUID], message: str, reply: str) -> None:
        with self._lock:
            old = self._items.get(key, (0, []))[1]
            new = [{"role": "user", "content": message}, {"role": "assistant", "content": reply}]
            self._items[key] = (monotonic() + MEMORY_SECONDS, [*old, *new][-MEMORY_MESSAGES:])


memory = Memory()


def _paused(db, course_id: UUID) -> bool:
    flags = dict(
        db.execute(
            select(CourseControl.course_id, CourseControl.agents_paused).where(
                or_(CourseControl.course_id.is_(None), CourseControl.course_id == course_id)
            )
        ).all()
    )
    return None not in flags or course_id not in flags or any(flags.values())  # fail closed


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


def _audit_model_calls(db, member: Member, calls: list[dict]) -> None:
    """The agent has no database role, so its §8 model-call records are written here."""
    for call in calls:
        audit.append(
            db,
            actor_kind="agent",
            actor_id=ACTOR,
            action="model_call",
            decision=call["decision"],
            on_behalf_of=member.user.id,
            course_id=member.course_id,
            args={k: call[k] for k in ("role", "input_sha256", "input_tokens", "output_tokens")},
            reason_code=call["reason_code"],
            model_id=call["model_id"],
            prompt_version=call["prompt_version"],
        )


def _ask(member: Member, message: str, history: list[dict], assignments: list[dict]) -> dict:
    course_id = member.course_id
    with session(ROLE, SessionContext("system", course_id=course_id)) as db:
        token = tokens.mint(db, "student_delegate", course_id=course_id, subject_id=member.user.id)
    try:
        return chat_agent.ask(
            {
                "student_id": str(member.user.id),
                "course_id": str(course_id),
                "token": token,
                "message": message,
                "history": history,
                "assignments": assignments,
            }
        )
    except (OSError, ValueError) as error:
        log.error("chat agent unavailable: %s", type(error).__name__)
        raise ApiError("internal") from None


@router.post("/courses/{course_id}/chat")
def chat(
    body: ChatRequest, member: Annotated[Member, Depends(require_course_member)]
) -> dict[str, Any]:
    if member.role != "student":
        raise ApiError("forbidden")
    conversation_id = body.conversation_id or uuid4()
    key = (member.user.id, member.course_id, conversation_id)

    def answer(reply: dict | None, notice: str | None = None) -> dict[str, Any]:
        return {"conversation_id": str(conversation_id), "reply": reply, "notice": notice}

    with session(ROLE, member.context()) as db:
        if _paused(db, member.course_id):
            return answer(None, "agents_paused")
        assignments = _assignments(db, member)
    if not _slots.acquire(blocking=False):
        raise ApiError("rate_limited")
    try:
        result = _ask(member, body.message, memory.get(key), assignments)
    finally:
        _slots.release()

    outcome = result["outcome"]
    reply = result["text"] if outcome == "answered" else LIMIT_REPLY
    with session(ROLE, member.context()) as db:
        _audit_model_calls(db, member, result["model_calls"])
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
                        {"role": "student", "text": body.message},
                        {"role": "assistant", "text": reply, "blocked": blocked},
                    ],
                )
            )
    if outcome == "paused":
        return answer(None, "agents_paused")
    if outcome == "error":
        raise ApiError("internal")
    if blocked:
        return answer(None, "answer_key_blocked")
    memory.add(key, body.message, reply)
    return answer({"text": reply, "sources": result["sources"]})
