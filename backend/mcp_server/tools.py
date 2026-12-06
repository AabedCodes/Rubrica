"""MCP tools (01-interfaces.md §5; C21, C33, C34). Walking-skeleton set: the three tools a
grading run needs. The delegate tools arrive with C6 and C7.

Every tool is a plain function (db, token, args) -> dict, registered in TOOLS with its
argument model and scope. backend.mcp_server.wrapper runs the shared steps around it
(scope, validation, RLS session, audit, fixed error codes), so no tool can skip one.

Rules for argument models:
- extra="forbid": unknown keys (e.g. a model-invented "score") are rejected (T-12);
- no student_id, user_id or course_id field: identity and course come from the token (C21);
- lengths and enums bounded.
"""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, insert, select

from backend.db.models import (
    GradingResult,
    ManualQueueItem,
    ProposedGrade,
    RubricCriterion,
    Submission,
)
from backend.identity.tokens import TokenContext
from backend.mcp_server.descriptions import DESCRIPTIONS
from backend.mcp_server.errors import ToolError

DISAGREEMENT_POINTS = Decimal(1)  # §7 starting value: attempts differ by more than 1 point
AGENT_FLAGS = ("quote_not_found", "feedback_contains_key_text")  # set per attempt by C5


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ListRunSubmissionsArgs(_Args):
    pass


class StoreProposedGradeArgs(_Args):
    result_ids: list[UUID] = Field(min_length=2, max_length=2)


class SendToManualQueueArgs(_Args):
    submission_id: UUID
    reason_code: Literal[
        "validator_rejected", "step_limit", "budget_exceeded", "grader_error", "paused"
    ]


def list_run_submissions(db, token: TokenContext, args: ListRunSubmissionsArgs) -> dict:
    ids = db.scalars(
        select(Submission.id)
        .where(Submission.assignment_id == token.assignment_id)
        .order_by(Submission.id)
    ).all()
    return {"submission_ids": [str(i) for i in ids]}


def _flags(first: GradingResult, second: GradingResult, max_total: Decimal) -> dict[str, bool]:
    """C36 flags (§7). full_marks and disagreement are computed here from the stored
    results. quote_not_found and feedback_contains_key_text need the submission text and
    the answer keys, which this server doesn't read with a grading-run token (T-01), so
    the grading agent stores them per attempt (grading_results.flags, migration 0012)
    and they are merged here. Only those two names are taken from the results."""
    flags: dict[str, bool] = {}
    for result in (first, second):
        for name in AGENT_FLAGS:
            if (result.flags or {}).get(name) is True:
                flags[name] = True
    a, b = first.scores or {}, second.scores or {}
    if any(
        abs(Decimal(str(a.get(k, 0))) - Decimal(str(b.get(k, 0)))) > DISAGREEMENT_POINTS
        for k in set(a) | set(b)
    ):
        flags["disagreement"] = True
    if max_total > 0 and first.total == max_total and second.total == max_total:
        flags["full_marks"] = True
    return flags


def store_proposed_grade(db, token: TokenContext, args: StoreProposedGradeArgs) -> dict:
    """C34: takes two result IDs, never a score. The orchestrator can choose which results
    to submit but cannot invent a number."""
    first_id, second_id = args.result_ids
    if first_id == second_id:
        raise ToolError("E_INVALID_ARGS")
    rows = db.scalars(
        select(GradingResult).where(GradingResult.id.in_(args.result_ids))
    ).all()  # RLS: only this run's results are visible
    if len(rows) != 2 or {r.run_id for r in rows} != {token.run_id}:
        raise ToolError("E_NOT_FOUND")
    first, second = sorted(rows, key=lambda r: r.attempt)
    if first.submission_id != second.submission_id or (first.attempt, second.attempt) != (1, 2):
        raise ToolError("E_INVALID_ARGS")
    if "rejected" in (first.validator_status, second.validator_status):
        raise ToolError("E_INVALID_ARGS")  # only the manual queue is left for this submission
    # One proposal per submission, even for parallel calls: the count below and the insert
    # run under a lock on the submission ID, held until this transaction ends.
    db.execute(
        select(
            func.pg_advisory_xact_lock(
                func.hashtextextended(f"proposed_grade:{first.submission_id}", 0)
            )
        )
    )
    already = db.scalar(
        select(func.count())
        .select_from(ProposedGrade)
        .where(ProposedGrade.submission_id == first.submission_id)
    )
    if already:
        raise ToolError("E_INVALID_ARGS")
    max_total = db.scalar(
        select(func.coalesce(func.sum(RubricCriterion.max_points), 0)).where(
            RubricCriterion.assignment_id == token.assignment_id
        )
    )
    grade_id = uuid4()  # client-side: inserts don't depend on RETURNING (SELECT) rights
    db.execute(
        insert(ProposedGrade).values(
            id=grade_id,
            submission_id=first.submission_id,
            result_ids=[first.id, second.id],
            status="pending",
            flags=_flags(first, second, Decimal(max_total)),
        )
    )
    return {"proposed_grade_id": str(grade_id)}


def send_to_manual_queue(db, token: TokenContext, args: SendToManualQueueArgs) -> dict:
    visible = db.scalar(
        select(Submission.id).where(
            Submission.id == args.submission_id,
            Submission.assignment_id == token.assignment_id,
        )
    )
    if visible is None:
        raise ToolError("E_NOT_FOUND")
    queue_id = uuid4()  # rubrica_mcp has INSERT but no SELECT on manual_queue
    db.execute(
        insert(ManualQueueItem).values(
            id=queue_id, submission_id=args.submission_id, reason_code=args.reason_code
        )
    )
    return {"queue_id": str(queue_id)}


@dataclass(frozen=True)
class ToolDef:
    name: str
    scope: str
    args_model: type[BaseModel]
    fn: Callable[[Any, TokenContext, Any], dict]

    @property
    def description(self) -> str:
        return DESCRIPTIONS[self.name]

    def input_schema(self) -> dict:
        return self.args_model.model_json_schema()


TOOLS: dict[str, ToolDef] = {
    d.name: d
    for d in (
        ToolDef(
            "list_run_submissions",
            "list_run_submissions",
            ListRunSubmissionsArgs,
            list_run_submissions,
        ),
        ToolDef(
            "store_proposed_grade",
            "store_proposed_grade",
            StoreProposedGradeArgs,
            store_proposed_grade,
        ),
        ToolDef(
            "send_to_manual_queue",
            "send_to_manual_queue",
            SendToManualQueueArgs,
            send_to_manual_queue,
        ),
    )
}


def tool_manifest() -> list[dict]:
    """Names, descriptions and input schemas, as listed to agents (C17 snapshot, C9 pinning)."""
    return [
        {"name": d.name, "description": d.description, "input_schema": d.input_schema()}
        for d in sorted(TOOLS.values(), key=lambda d: d.name)
    ]
