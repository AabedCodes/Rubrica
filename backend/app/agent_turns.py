"""What the chat and instructor-agent routes share (C6, C7; C22, C30, C32).

The recent conversation is kept in this process's memory, never read back from
chat_transcripts (C22), and holds only replies the user was shown.
"""

import logging
from threading import BoundedSemaphore, Lock
from time import monotonic
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select, text

from backend.app import internal
from backend.app.errors import ApiError
from backend.app.security import ROLE, Member
from backend.common import audit, settings
from backend.db.models import CourseControl
from backend.db.session import SessionContext, session
from backend.identity import limits, tokens

log = logging.getLogger("rubrica.web")

MEMORY_SECONDS = 30 * 60
MEMORY_MESSAGES = 12  # the last 6 exchanges
BUDGET_REPLY = "This course's AI assistant has reached its limit for today. Try again tomorrow."
# Each turn holds a worker thread while the model answers; the rest of the app needs some too.
slots = BoundedSemaphore(8)

Key = tuple[str, UUID, UUID, UUID]  # agent, user, course, conversation


class TurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[str, Field(min_length=1, max_length=4000, pattern=r"^[^\x00]+$")]
    conversation_id: UUID | None = None


class Memory:
    """Recent messages per conversation."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._items: dict[Key, tuple[float, list[dict]]] = {}

    def get(self, key: Key) -> list[dict]:
        now = monotonic()
        with self._lock:
            self._items = {k: v for k, v in self._items.items() if v[0] > now}
            return list(self._items.get(key, (0, []))[1])

    def add(self, key: Key, message: str, reply: str) -> None:
        with self._lock:
            old = self._items.get(key, (0, []))[1]
            new = [{"role": "user", "content": message}, {"role": "assistant", "content": reply}]
            self._items[key] = (monotonic() + MEMORY_SECONDS, [*old, *new][-MEMORY_MESSAGES:])


memory = Memory()


def paused(db, course_id: UUID) -> bool:
    flags = dict(
        db.execute(
            select(CourseControl.course_id, CourseControl.agents_paused).where(
                or_(CourseControl.course_id.is_(None), CourseControl.course_id == course_id)
            )
        ).all()
    )
    return None not in flags or course_id not in flags or any(flags.values())  # fail closed


def check_rate(member: Member, agent: str) -> None:
    """C10, T-25: messages per user and agent. The first refusal in a window is audited; later
    ones aren't, so a flood can't fill the audit log."""
    key = f"{agent}:{member.user.id}"
    for window in (limits.messages_per_minute, limits.messages_per_day):
        count = window.take(key)
        if count <= window.limit:
            continue
        if count == window.limit + 1:
            with session(ROLE, member.context()) as db:
                audit.append(
                    db,
                    actor_kind="user",
                    actor_id=str(member.user.id),
                    on_behalf_of=member.user.id,
                    course_id=member.course_id,
                    action="agent_message",
                    decision="denied",
                    args={"agent": agent},
                    reason_code="rate_limited",
                )
        raise ApiError("rate_limited")


def _reserve(member: Member) -> bool:
    with session(ROLE, member.context()) as db:
        return bool(
            db.scalar(text("SELECT public.reserve_budget(:n)"), {"n": settings.TURN_TOKENS})
        )


def _settle(member: Member, calls: list[dict]) -> None:
    """Not called when the agent fails to answer: its use is unknown, so the hold stays."""
    spent = sum(c["input_tokens"] + c["output_tokens"] for c in calls)
    with session(ROLE, member.context()) as db:
        db.execute(
            text("SELECT public.settle_budget(:held, :spent)"),
            {"held": settings.TURN_TOKENS, "spent": spent},
        )


def ask(
    agent: str,
    kind: tokens.Kind,
    member: Member,
    message: str,
    key: Key,
    assignments: list[dict],
    attachments: list[dict] | None = None,
) -> dict:
    """One turn of `agent` with a fresh delegate token for this user and course. The outcome
    is "budget" when the course's tokens for today are used up (C10)."""
    course_id = member.course_id
    if not slots.acquire(blocking=False):
        raise ApiError("rate_limited")
    try:
        if not _reserve(member):
            return {"outcome": "budget", "text": None, "sources": [], "model_calls": []}
        with session(ROLE, SessionContext("system", course_id=course_id)) as db:
            token = tokens.mint(db, kind, course_id=course_id, subject_id=member.user.id)
        turn = {
            "user_id": str(member.user.id),
            "course_id": str(course_id),
            "token": token,
            "message": message,
            "history": memory.get(key),
            "assignments": assignments,
            "token_budget": settings.TURN_TOKENS,
        }
        if attachments:
            turn["attachments"] = attachments  # chat only: read as untrusted (C01)
        result = internal.ask_agent(agent, turn)
        _settle(member, result["model_calls"])
        if result["outcome"] == "tool_list_changed":
            _audit_tool_list(member, agent)
        with session(ROLE, member.context()) as db:
            if paused(db, course_id):  # paused while the model was answering
                result["outcome"] = "paused"
        return result
    except (OSError, ValueError) as error:
        log.error("%s unavailable: %s", agent, type(error).__name__)
        raise ApiError("internal") from None
    finally:
        slots.release()


def _audit_tool_list(member: Member, agent: str) -> None:
    """T-18. Migration 0017 turns this reason code into an alert."""
    with session(ROLE, member.context()) as db:
        audit.append(
            db,
            actor_kind="agent",
            actor_id=agent,
            on_behalf_of=member.user.id,
            course_id=member.course_id,
            action="list_tools",
            decision="denied",
            reason_code="tool_list_changed",
        )


def audit_model_calls(db, member: Member, agent: str, calls: list[dict]) -> None:
    """The agents have no database role, so their §8 model-call records are written here."""
    for call in calls:
        audit.append(
            db,
            actor_kind="agent",
            actor_id=agent,
            action="model_call",
            decision=call["decision"],
            on_behalf_of=member.user.id,
            course_id=member.course_id,
            args={k: call[k] for k in ("role", "input_sha256", "input_tokens", "output_tokens")},
            reason_code=call["reason_code"],
            model_id=call["model_id"],
            prompt_version=call["prompt_version"],
        )
