"""Hooks the GuardedClient calls on every model call, with stand-in implementations (C1).

The real implementations belong to other tasks and plug in through these protocols:
pause switch from course_controls (E10, C30), budget caps (E9, C10) and the hash-chained
audit log D6 (E6, §8). Until they land, get_client() uses the stand-ins below.
"""

import json
import logging
from dataclasses import asdict, dataclass
from typing import Protocol
from uuid import UUID

from backend.llm.errors import BudgetExceeded, Paused

audit_log = logging.getLogger("rubrica.llm.audit")


@dataclass(frozen=True)
class ModelCallRecord:
    """One audit row per model call (01-interfaces.md §8). IDs, hashes and counts only."""

    actor_id: str
    on_behalf_of: UUID | None
    course_id: UUID | None
    role: str
    model_id: str | None
    prompt_version: str | None
    input_sha256: str
    input_tokens: int
    output_tokens: int
    decision: str  # allowed | denied
    reason_code: str | None = None


class Controls(Protocol):
    def raise_if_paused(self, course_id: UUID | None) -> None: ...


class Budget(Protocol):
    def reserve(self, course_id: UUID | None, role: str, max_output_tokens: int) -> int: ...

    def settle(
        self, course_id: UUID | None, reserved: int, input_tokens: int, output_tokens: int
    ) -> None: ...


class Audit(Protocol):
    def model_call(self, record: ModelCallRecord) -> None: ...


class InMemoryControls:
    """Stand-in pause switch. A course is paused, or everything is (kill switch)."""

    def __init__(self) -> None:
        self.paused_courses: set[UUID] = set()
        self.kill_switch = False

    def pause(self, course_id: UUID) -> None:
        self.paused_courses.add(course_id)

    def raise_if_paused(self, course_id: UUID | None) -> None:
        if self.kill_switch or (course_id is not None and course_id in self.paused_courses):
            raise Paused("agents are paused")


class TokenBudget:
    """Stand-in budget in tokens per course; None means unlimited.

    reserve() holds max_output_tokens before the call, settle() replaces the hold with
    the tokens actually used (input + output). E9 replaces this with the USD cap.
    """

    def __init__(self, limit_tokens: int | None = None) -> None:
        self.limit_tokens = limit_tokens
        self.used: dict[UUID | None, int] = {}

    def reserve(self, course_id: UUID | None, role: str, max_output_tokens: int) -> int:
        used = self.used.get(course_id, 0)
        if self.limit_tokens is not None and used + max_output_tokens > self.limit_tokens:
            raise BudgetExceeded("budget exceeded")
        self.used[course_id] = used + max_output_tokens
        return max_output_tokens

    def settle(
        self, course_id: UUID | None, reserved: int, input_tokens: int, output_tokens: int
    ) -> None:
        self.used[course_id] = self.used.get(course_id, 0) - reserved + input_tokens + output_tokens


class InMemoryAudit:
    """Stand-in audit sink for tests."""

    def __init__(self) -> None:
        self.records: list[ModelCallRecord] = []

    def model_call(self, record: ModelCallRecord) -> None:
        self.records.append(record)


class LogAudit:
    """Stand-in audit sink for services until E6's audit library exists: one JSON log line
    per call, with the same fields as the audit row and no prompt text."""

    def model_call(self, record: ModelCallRecord) -> None:
        audit_log.info(json.dumps(asdict(record), default=str, sort_keys=True))
