"""grade_submission: the orchestrator's local tool (process 2; C18, C19, C02, C12).

It runs the assembler, two independent quarantined grader calls and the validator, stores
both attempts in grading_results (as rubrica_grading, RLS limited to this run), and returns
to the orchestrator only IDs, numbers and status codes: never feedback or submission text
(R8: the orchestrator has tools but never reads untrusted text).

Walking skeleton (C4): no course retrieval (C35), no citations (C8), no objective marking
(C20). Those join in C5/C8.
"""

import logging
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import insert, select

from backend.agents.common.context import AgentContext
from backend.agents.grading import assembler, config, grader, validator
from backend.common import audit
from backend.db.models import AnswerKey, Assignment, GradingResult, RubricCriterion, Submission
from backend.db.session import SessionContext, session
from backend.llm.errors import BudgetExceeded, Paused
from backend.llm.types import ToolSpec

log = logging.getLogger(__name__)

ROLE = "rubrica_grading"
SPEC = ToolSpec(
    name="grade_submission",
    description=(
        "Grade one submission of this run with two independent grader attempts. Returns "
        "the two result IDs, the code-computed totals, each attempt's validator status and "
        "whether the attempts disagree. Never returns submission text or feedback."
    ),
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "required": ["submission_id"],
        "properties": {"submission_id": {"type": "string", "format": "uuid"}},
    },
)


@dataclass(frozen=True)
class GradingJob:
    """What the worker receives with a run (the token comes with the job, C21)."""

    run_id: UUID
    course_id: UUID
    assignment_id: UUID


@dataclass(frozen=True)
class _Loaded:
    title: str
    text: str
    criteria: list[assembler.Criterion]
    keys: dict[UUID, str]


class GradeSubmission:
    spec = SPEC

    def __init__(self, client, job: GradingJob) -> None:
        self._client = client
        self._job = job
        self.result_submission: dict[str, str] = {}  # result ID -> submission ID

    def _db(self):
        return session(
            ROLE,
            SessionContext("grading_run", course_id=self._job.course_id, run_id=self._job.run_id),
        )

    def _load(self, sid: UUID) -> _Loaded | None:
        job = self._job
        with self._db() as db:
            sub = db.execute(
                select(Submission.extracted_text, Submission.body_text).where(
                    Submission.id == sid, Submission.assignment_id == job.assignment_id
                )
            ).one_or_none()  # no student_id: prompts know submissions by ID only (C12)
            if sub is None:
                return None
            title = db.scalar(select(Assignment.title).where(Assignment.id == job.assignment_id))
            rows = db.execute(
                select(RubricCriterion.id, RubricCriterion.label, RubricCriterion.max_points)
                .where(
                    RubricCriterion.assignment_id == job.assignment_id,
                    RubricCriterion.kind == "open",
                )
                .order_by(RubricCriterion.position)
            ).all()
            keys = dict(
                db.execute(
                    select(AnswerKey.criterion_id, AnswerKey.content).where(
                        AnswerKey.assignment_id == job.assignment_id
                    )
                ).all()
            )  # RLS: approved keys only (0003 grading policy)
        criteria = [assembler.Criterion(r.id, r.label, Decimal(r.max_points)) for r in rows]
        return _Loaded(title or "", sub.extracted_text or sub.body_text or "", criteria, keys)

    def _audit(self, db, decision, *, sid=None, reason=None, summary=None) -> None:
        audit.append(
            db,
            actor_kind="agent",
            actor_id="grading-agent",
            action="tool:grade_submission",
            decision=decision,
            on_behalf_of=self._job.run_id,
            course_id=self._job.course_id,
            args={"submission_id": sid} if sid else None,
            reason_code=reason,
            result_summary=summary,
        )

    def _deny(self, code: str, sid: UUID | None = None) -> dict:
        with self._db() as db:
            self._audit(db, "denied", sid=sid, reason=code)
        return {"error": code}

    def run(self, arguments: dict, ctx: AgentContext) -> dict:
        if set(arguments) != {"submission_id"}:
            return self._deny("E_INVALID_ARGS")
        try:
            sid = UUID(str(arguments["submission_id"]))
        except ValueError:
            return self._deny("E_INVALID_ARGS")
        loaded = self._load(sid)
        if loaded is None or not loaded.criteria:
            return self._deny("E_NOT_FOUND", sid)

        prompt = assembler.grader_prompt(
            assignment_title=loaded.title,
            criteria=loaded.criteria,
            answer_keys=loaded.keys,
            submission_id=sid,
            submission_text=loaded.text,
        )
        rows, checks, grader_error = [], [], False
        for attempt in range(1, config.ATTEMPTS + 1):  # C19: independent calls
            try:
                out = grader.run(self._client, prompt, ctx)
                check = validator.check(out.structured, loaded.criteria, loaded.text)
                model_id = out.model_id
            except (Paused, BudgetExceeded):
                raise  # the harness stops the run
            except Exception:
                log.exception("grader call failed (attempt %d)", attempt)
                grader_error = True
                check, model_id, out = validator.Check("rejected", "grader_error"), "none", None
            checks.append(check)
            rows.append(self._row(sid, attempt, out, check, model_id, prompt.prompt_version))

        with self._db() as db:
            db.execute(insert(GradingResult), rows)
            self._audit(
                db,
                "allowed",
                sid=sid,
                summary={
                    "result_ids": [r["id"] for r in rows],
                    "validator_status": [c.status for c in checks],
                },
            )
        for r in rows:
            self.result_submission[str(r["id"])] = str(sid)

        accepted = [c for c in checks if c.status == "accepted"]
        return {
            "submission_id": str(sid),
            "result_ids": [str(r["id"]) for r in rows],
            "totals": [float(c.total) if c.total is not None else None for c in checks],
            "validator_status": [c.status for c in checks],
            "disagreement": len(accepted) == 2
            and validator.disagree(
                accepted[0].scores, accepted[1].scores, Decimal(config.DISAGREEMENT_POINTS)
            ),
            "grader_error": grader_error,
        }

    def _row(self, sid, attempt, out, check, model_id, prompt_version) -> dict:
        structured = out.structured if out is not None and isinstance(out.structured, dict) else {}
        accepted = check.status == "accepted"
        return {
            "id": uuid4(),
            "run_id": self._job.run_id,
            "submission_id": sid,
            "attempt": attempt,
            "scores": {k: float(v) for k, v in check.scores.items()} if accepted else None,
            "total": check.total if accepted else None,
            "feedback": structured.get("feedback") if accepted else None,
            "quotes": structured.get("quotes") if accepted else None,
            "model_id": model_id,
            "prompt_version": prompt_version,
            "validator_status": check.status,
        }
