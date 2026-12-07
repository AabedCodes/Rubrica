"""MCP tools (01-interfaces.md §5; C21, C33, C34). The grading-run tools (C2),
the student chat tools (C6) and the instructor agent's tools (C7).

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
from functools import cache
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, insert, select, text

from backend.db.models import (
    Appeal,
    Assignment,
    Draft,
    GradeChangeProposal,
    GradingResult,
    ManualQueueItem,
    ProposedGrade,
    RubricCriterion,
    Submission,
)
from backend.identity.tokens import TokenContext
from backend.mcp_server.descriptions import DESCRIPTIONS
from backend.mcp_server.errors import ToolError
from backend.retrieval.embedding import load_embedding
from backend.retrieval.search import Embed, search_for_agent

DISAGREEMENT_POINTS = Decimal(1)  # §7 starting value: attempts differ by more than 1 point
MAX_APPEALS = 20
# Set by the grading agent on grading_results (C5, C8).
AGENT_FLAGS = ("quote_not_found", "feedback_contains_key_text", "citation_not_supported")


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


class _Criterion(_Args):
    label: str = Field(min_length=1, max_length=200, pattern=r"\S")
    max_points: float = Field(gt=0, le=100, multiple_of=0.5, allow_inf_nan=False)
    kind: Literal["objective", "open"]


class _Choice(_Args):
    type: Literal["choice"]
    value: str = Field(min_length=1, max_length=200, pattern=r"\S")


class _Numeric(_Args):
    type: Literal["numeric"]
    value: float = Field(allow_inf_nan=False)
    tolerance: float = Field(default=0, ge=0, allow_inf_nan=False)


class _KeyEntry(_Args):
    criterion_id: UUID
    content: str = Field(min_length=1, max_length=5000, pattern=r"\S")
    expected: _Choice | _Numeric | None = None


class _Score(_Args):
    criterion_id: UUID
    score: float = Field(allow_inf_nan=False)  # the range depends on the criterion: E_RANGE


class GetAssignmentArgs(_Args):
    assignment_id: UUID


class ListAppealsArgs(_Args):
    status: Literal["open", "proposed"] | None = None


class DraftAssignmentArgs(_Args):
    title: str = Field(min_length=1, max_length=200, pattern=r"\S")
    instructions: str = Field(min_length=1, max_length=20_000, pattern=r"\S")
    criteria: list[_Criterion] = Field(min_length=1, max_length=20)


class DraftAnswerKeyArgs(_Args):
    assignment_id: UUID
    entries: list[_KeyEntry] = Field(min_length=1, max_length=20)


class ProposeGradeChangeArgs(_Args):
    appeal_id: UUID
    scores: list[_Score] = Field(min_length=1, max_length=20)
    rationale: str = Field(min_length=1, max_length=2000, pattern=r"\S")


def _ungraded(db) -> list[UUID]:
    """The run's submissions with no grade and nothing waiting in the manual queue (0015)."""
    return list(db.scalars(text("SELECT public.run_ungraded_submissions()")))


def list_run_submissions(db, token: TokenContext, args: ListRunSubmissionsArgs) -> dict:
    """Only submissions that still need a grade, so a second run picks up the rest."""
    ids = _ungraded(db)
    return {"submission_ids": [str(i) for i in ids]}


def _flags(first: GradingResult, second: GradingResult, max_total: Decimal) -> dict[str, bool]:
    """C36 flags (§7). full_marks and disagreement are computed here from the stored
    results. The AGENT_FLAGS need the submission text, the answer keys or web pages, which
    this server doesn't read with a grading-run token (T-01), so the grading agent stores
    them on grading_results.flags (migration 0012) and they are merged here. Only those
    names are taken from the results."""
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


def _lock_ungraded(db, submission_id: UUID) -> None:
    db.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(f"grade:{submission_id}", 0)))
    )
    if submission_id not in _ungraded(db):
        raise ToolError("E_INVALID_ARGS")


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
    # One proposal or queue item per submission, even for parallel calls: the check below and
    # the insert run under a lock on the submission ID, held until this transaction ends.
    _lock_ungraded(db, first.submission_id)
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
    _lock_ungraded(db, args.submission_id)
    queue_id = uuid4()  # rubrica_mcp has INSERT but no SELECT on manual_queue
    db.execute(
        insert(ManualQueueItem).values(
            id=queue_id, submission_id=args.submission_id, reason_code=args.reason_code
        )
    )
    return {"queue_id": str(queue_id)}


class SearchCourseMaterialArgs(_Args):
    query: str = Field(min_length=1, max_length=500)
    k: int = Field(default=4, ge=1, le=8)


class GetMyFeedbackArgs(_Args):
    assignment_id: UUID


class OpenAppealArgs(_Args):
    submission_id: UUID
    reason_text: str = Field(min_length=1, max_length=2000)


@cache
def _embedder() -> Embed:
    """The verified local BGE model, loaded on the first search (embedding image only)."""
    return load_embedding()


def search_course_material(db, token: TokenContext, args: SearchCourseMaterialArgs) -> dict:
    """Published chunks of the token's course (RLS). The text is untrusted: the agent wraps it."""
    if not args.query.strip():
        raise ToolError("E_INVALID_ARGS")
    chunks = search_for_agent(db, args.query, args.k, embed=lambda text: _embedder()(text))
    return {
        "results": [
            {
                "text": c.text,
                "source_label": c.source_label,
                "trust": _trust(c),
                "material_id": str(c.material_id) if c.material_id else None,
            }
            for c in chunks
        ]
    }


def _trust(chunk) -> str:
    """The §10.2 labels. Any blog text not known to be an instructor's post counts as a
    student comment."""
    if chunk.material_id is not None:
        return chunk.trust  # instructor | third_party
    is_post = chunk.trust == "instructor" and chunk.source_label == "Instructor blog post"
    return "blog_post" if is_post else "student_comment"


def get_my_feedback(db, token: TokenContext, args: GetMyFeedbackArgs) -> dict:
    """The token's student only: the ID comes from the token, and RLS checks it again (T-05)."""
    grade = db.execute(
        select(
            ProposedGrade.submission_id,
            ProposedGrade.result_ids,
            ProposedGrade.final_scores,
            ProposedGrade.final_total,
        )
        .join(Submission, Submission.id == ProposedGrade.submission_id)
        .where(
            Submission.assignment_id == args.assignment_id,
            Submission.student_id == token.subject_id,
            ProposedGrade.status == "released",
        )
        .order_by(ProposedGrade.released_at.desc())
        .limit(1)
    ).one_or_none()
    if grade is None:
        raise ToolError("E_NOT_FOUND")
    feedback = (
        db.scalar(
            select(GradingResult.feedback)
            .where(GradingResult.id.in_(grade.result_ids))
            .order_by(GradingResult.attempt)
            .limit(1)
        )
        or {}
    )
    criteria = db.execute(
        select(RubricCriterion.id, RubricCriterion.label, RubricCriterion.max_points)
        .where(RubricCriterion.assignment_id == args.assignment_id)
        .order_by(RubricCriterion.position)
    ).all()
    scores = grade.final_scores or {}
    return {
        "submission_id": str(grade.submission_id),
        "total": None if grade.final_total is None else float(grade.final_total),
        "max_total": float(sum(c.max_points for c in criteria)),
        "criteria": [
            {
                "label": c.label,
                "score": scores.get(str(c.id)),
                "max_points": float(c.max_points),
                "feedback": feedback.get(str(c.id)),
            }
            for c in criteria
        ],
    }


def open_appeal(db, token: TokenContext, args: OpenAppealArgs) -> dict:
    """One undecided appeal per submission, on the token's own released grade."""
    if not args.reason_text.strip():
        raise ToolError("E_INVALID_ARGS")
    released = db.scalar(
        select(func.count())
        .select_from(ProposedGrade)
        .join(Submission, Submission.id == ProposedGrade.submission_id)
        .where(
            Submission.id == args.submission_id,
            Submission.student_id == token.subject_id,
            ProposedGrade.status == "released",
        )
    )
    if not released:
        raise ToolError("E_NOT_FOUND")
    db.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(f"appeal:{args.submission_id}", 0)))
    )
    undecided = db.scalar(
        select(func.count())
        .select_from(Appeal)
        .where(Appeal.submission_id == args.submission_id, Appeal.status != "decided")
    )
    if undecided:
        raise ToolError("E_INVALID_ARGS")
    appeal_id = uuid4()
    db.execute(
        insert(Appeal.__table__)
        .inline()
        .values(
            id=appeal_id,
            submission_id=args.submission_id,
            student_id=token.subject_id,
            reason_text=args.reason_text,
            status="open",
        )
    )
    return {"appeal_id": str(appeal_id)}


# ---------------------------------------------------------------- instructor agent (C7)


def _criteria(db, assignment_id: UUID) -> dict[UUID, RubricCriterion]:
    rows = db.scalars(
        select(RubricCriterion)
        .where(RubricCriterion.assignment_id == assignment_id)
        .order_by(RubricCriterion.position)
    )
    return {c.id: c for c in rows}


def _by_criterion(items, criteria: dict[UUID, RubricCriterion]) -> dict:
    """Each item names a different criterion of this assignment, or E_INVALID_ARGS."""
    found = {i.criterion_id: i for i in items}
    if len(found) != len(items) or not found.keys() <= criteria.keys():
        raise ToolError("E_INVALID_ARGS")
    return found


def get_assignment(db, token: TokenContext, args: GetAssignmentArgs) -> dict:
    """The assignment and its rubric, never its answer key."""
    row = db.get(Assignment, args.assignment_id)  # RLS: the token's course
    if row is None:
        raise ToolError("E_NOT_FOUND")
    return {
        "assignment_id": str(row.id),
        "title": row.title,
        "instructions": row.instructions,
        "status": row.status,
        "criteria": [
            {
                "criterion_id": str(c.id),
                "label": c.label,
                "max_points": float(c.max_points),
                "kind": c.kind,
            }
            for c in _criteria(db, row.id).values()
        ],
    }


def _released_grade(db, submission_id: UUID):
    return db.execute(
        select(ProposedGrade.result_ids, ProposedGrade.final_scores, ProposedGrade.final_total)
        .where(ProposedGrade.submission_id == submission_id, ProposedGrade.status == "released")
        .order_by(ProposedGrade.released_at.desc())
        .limit(1)
    ).one_or_none()


def list_appeals(db, token: TokenContext, args: ListAppealsArgs) -> dict:
    """Undecided appeals of the token's course, oldest first, with no student names or IDs
    (C12). reason_text is written by a student: the agent wraps it as untrusted (T-02)."""
    wanted = [args.status] if args.status else ["open", "proposed"]
    rows = db.execute(
        select(
            Appeal.id,
            Appeal.submission_id,
            Appeal.reason_text,
            Appeal.status,
            Assignment.id.label("assignment_id"),
            Assignment.title,
        )
        .join(Submission, Submission.id == Appeal.submission_id)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .where(Appeal.status.in_(wanted))
        .order_by(Appeal.created_at, Appeal.id)
        .limit(MAX_APPEALS + 1)
    ).all()
    appeals = []
    for row in rows[:MAX_APPEALS]:
        grade = _released_grade(db, row.submission_id)
        scores = (grade.final_scores if grade else None) or {}
        feedback = None
        if grade:
            feedback = db.scalar(
                select(GradingResult.feedback)
                .where(GradingResult.id.in_(grade.result_ids))
                .order_by(GradingResult.attempt)
                .limit(1)
            )
        appeals.append(
            {
                "appeal_id": str(row.id),
                "submission_id": str(row.submission_id),
                "assignment_id": str(row.assignment_id),
                "assignment_title": row.title,
                "status": row.status,
                "reason_text": row.reason_text,
                "criteria": [
                    {
                        "criterion_id": str(c.id),
                        "label": c.label,
                        "max_points": float(c.max_points),
                        "kind": c.kind,
                        "score": scores.get(str(c.id)),
                        "feedback": (feedback or {}).get(str(c.id)),
                    }
                    for c in _criteria(db, row.assignment_id).values()
                ],
            }
        )
    return {"appeals": appeals, "more": len(rows) > MAX_APPEALS}


def _insert_draft(db, token: TokenContext, kind: str, payload: dict) -> dict:
    draft_id = uuid4()
    db.execute(
        insert(Draft.__table__)
        .inline()
        .values(
            id=draft_id,
            course_id=token.course_id,
            kind=kind,
            payload=payload,
            created_by_agent="instructor-agent",
            status="pending",
        )
    )
    return {"draft_id": str(draft_id)}


def draft_assignment(db, token: TokenContext, args: DraftAssignmentArgs) -> dict:
    return _insert_draft(db, token, "assignment", args.model_dump(mode="json"))


def draft_answer_key(db, token: TokenContext, args: DraftAnswerKeyArgs) -> dict:
    """Objective criteria need an `expected` value and open ones can't have one (§3.1)."""
    title = db.scalar(select(Assignment.title).where(Assignment.id == args.assignment_id))
    if title is None:
        raise ToolError("E_NOT_FOUND")
    criteria = _criteria(db, args.assignment_id)
    entries = []
    for criterion_id, entry in _by_criterion(args.entries, criteria).items():
        criterion = criteria[criterion_id]
        if (criterion.kind == "objective") != (entry.expected is not None):
            raise ToolError("E_INVALID_ARGS")
        entries.append({**entry.model_dump(mode="json"), "label": criterion.label})
    payload = {
        "assignment_id": str(args.assignment_id),
        "assignment_title": title,
        "entries": entries,
    }
    return _insert_draft(db, token, "answer_key", payload)


def propose_grade_change(db, token: TokenContext, args: ProposeGradeChangeArgs) -> dict:
    """A pending proposal only. The instructor decides it through the release service (C05)."""
    db.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(f"proposal:{args.appeal_id}", 0)))
    )
    appeal = db.execute(
        select(Appeal.submission_id, Appeal.status, Submission.assignment_id)
        .join(Submission, Submission.id == Appeal.submission_id)
        .where(Appeal.id == args.appeal_id)
    ).one_or_none()
    if appeal is None:
        raise ToolError("E_NOT_FOUND")
    grade = _released_grade(db, appeal.submission_id)
    if appeal.status != "open" or grade is None or grade.final_scores is None:
        raise ToolError("E_INVALID_ARGS")
    criteria = _criteria(db, appeal.assignment_id)
    scores = {}
    for criterion_id, item in _by_criterion(args.scores, criteria).items():
        if not 0 <= item.score <= criteria[criterion_id].max_points or (item.score * 2) % 1:
            raise ToolError("E_RANGE")
        scores[str(criterion_id)] = item.score
    proposal_id = uuid4()
    db.execute(
        insert(GradeChangeProposal.__table__)
        .inline()
        .values(
            id=proposal_id,
            appeal_id=args.appeal_id,
            submission_id=appeal.submission_id,
            proposed_scores=scores,
            rationale=args.rationale,
            status="pending",
        )
    )  # a trigger moves the appeal to `proposed` (migration 0014)
    return {"proposal_id": str(proposal_id)}


def _same(result: dict) -> dict:
    return result


@dataclass(frozen=True)
class ToolDef:
    name: str
    scope: str
    args_model: type[BaseModel]
    fn: Callable[[Any, TokenContext, Any], dict]
    # What the audit row keeps of the result: IDs and counts, never text (§8).
    summary: Callable[[dict], dict] = _same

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
        ToolDef(
            "search_course_material",
            "search_course_material",
            SearchCourseMaterialArgs,
            search_course_material,
            summary=lambda r: {"results": len(r["results"])},
        ),
        ToolDef(
            "get_my_feedback",
            "get_my_feedback",
            GetMyFeedbackArgs,
            get_my_feedback,
            summary=lambda r: {"submission_id": r["submission_id"]},
        ),
        ToolDef("open_appeal", "open_appeal", OpenAppealArgs, open_appeal),
        ToolDef(
            "get_assignment",
            "get_assignment",
            GetAssignmentArgs,
            get_assignment,
            summary=lambda r: {"assignment_id": r["assignment_id"]},
        ),
        ToolDef(
            "list_appeals",
            "list_appeals",
            ListAppealsArgs,
            list_appeals,
            summary=lambda r: {"appeals": len(r["appeals"])},
        ),
        ToolDef("draft_assignment", "draft_assignment", DraftAssignmentArgs, draft_assignment),
        ToolDef("draft_answer_key", "draft_answer_key", DraftAnswerKeyArgs, draft_answer_key),
        ToolDef(
            "propose_grade_change",
            "propose_grade_change",
            ProposeGradeChangeArgs,
            propose_grade_change,
        ),
    )
}


def tool_manifest() -> list[dict]:
    """Names, descriptions and input schemas, as listed to agents (C17 snapshot, C9 pinning)."""
    return [
        {"name": d.name, "description": d.description, "input_schema": d.input_schema()}
        for d in sorted(TOOLS.values(), key=lambda d: d.name)
    ]
