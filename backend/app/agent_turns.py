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
from sqlalchemy import or_, select

from backend.app import internal
from backend.app.errors import ApiError
from backend.app.security import ROLE, Member
from backend.common import audit
from backend.db.models import CourseControl
from backend.db.session import SessionContext, session
from backend.identity import tokens

log = logging.getLogger("rubrica.web")

MEMORY_SECONDS = 30 * 60
MEMORY_MESSAGES = 12  # the last 6 exchanges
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


def ask(
    agent: str, kind: tokens.Kind, member: Member, message: str, key: Key, assignments: list[dict]
) -> dict:
    """One turn of `agent` with a fresh delegate token for this user and course."""
    course_id = member.course_id
    if not slots.acquire(blocking=False):
        raise ApiError("rate_limited")
    try:
        with session(ROLE, SessionContext("system", course_id=course_id)) as db:
            token = tokens.mint(db, kind, course_id=course_id, subject_id=member.user.id)
        turn = {
            "user_id": str(member.user.id),
            "course_id": str(course_id),
            "token": token,
            "message": message,
            "history": memory.get(key),
            "assignments": assignments,
        }
        result = internal.ask_agent(agent, turn)
        with session(ROLE, member.context()) as db:
            if paused(db, course_id):  # paused while the model was answering
                result["outcome"] = "paused"
        return result
    except (OSError, ValueError) as error:
        log.error("%s unavailable: %s", agent, type(error).__name__)
        raise ApiError("internal") from None
    finally:
        slots.release()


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
