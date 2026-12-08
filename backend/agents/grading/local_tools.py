"""grade_submission: the orchestrator's local tool (process 2; C18, C19, C02, C12).

It runs the assembler, two independent quarantined grader calls and the validator, stores
both attempts in grading_results (as rubrica_grading, RLS limited to this run), and returns
to the orchestrator only IDs, numbers and status codes: never feedback or submission text
(R8: the orchestrator has tools but never reads untrusted text).

C5 adds: objective criteria marked by code (C20, objective.py), course excerpts the
assembler searches for itself (C35), and per-attempt flags stored on grading_results
(C36: quote_not_found, feedback_contains_key_text). C8 adds the citation check
(citations.py), which can only add the citation_not_supported flag.

A submission whose objective criteria can't be marked (no approved key with an `expected`
value) is not sent to the grader at all: both attempts are stored as rejected with reason
`objective_key_missing`, so store_proposed_grade refuses them and the orchestrator can
only queue the submission for an instructor.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import insert, select

from backend.agents.common.context import AgentContext
from backend.agents.grading import assembler, citations, config, grader, objective, validator
from backend.common import audit
from backend.db.models import (
    AnswerKey,
    Assignment,
    CitationVerdict,
    GradingResult,
    RubricCriterion,
    Submission,
)
from backend.db.session import SessionContext, session
from backend.llm.errors import BudgetExceeded, Paused
from backend.llm.types import ToolSpec
from backend.retrieval.search import Chunk, Embed, search_for_grading

log = logging.getLogger(__name__)

ROLE = "rubrica_grading"
SPEC = ToolSpec(
    name="grade_submission",
    description=(
        "Grade one submission of this run with two independent grader attempts. Returns "
        "the two result IDs, the code-computed totals, each attempt's validator status and "
        "whether the attempts disagree, and one verdict per web citation. Never returns "
        "submission text, page text or feedback."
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
    marks: objective.Marks = field(default_factory=lambda: objective.Marks({}, frozenset()))
    excerpts: list[Chunk] = field(default_factory=list)


def _default_embed() -> Embed:
    from backend.retrieval.embedding import load_embedding  # loads torch: only when needed

    return load_embedding()


class GradeSubmission:
    spec = SPEC

    def __init__(
        self, client, job: GradingJob, *, embed: Embed | Callable[[], Embed] | None = None
    ) -> None:
        self._client = client
        self._job = job
        self._embed_arg = embed
        self._embed: Embed | None = None
        self.result_submission: dict[str, str] = {}  # result ID -> submission ID

    def _embedder(self) -> Embed:
        if self._embed is None:
            self._embed = self._embed_arg or _default_embed()
        return self._embed

    def _search(self, db, title: str, criteria: list[assembler.Criterion]) -> list[Chunk]:
        """C35. A retrieval failure grades without excerpts rather than stopping the run:
        excerpts are background, the rubric is the standard."""
        try:
            return search_for_grading(
                db,
                self._job.course_id,
                assembler.search_query(title, criteria),
                assembler.EXCERPTS,
                embed=self._embedder(),
            )
        except Exception:
            log.exception("course search failed; grading without excerpts")
            return []

    def _db(self):
        return session(
            ROLE,
            SessionContext("grading_run", course_id=self._job.course_id, run_id=self._job.run_id),
        )

    def _load(self, sid: UUID) -> _Loaded | None:
        job = self._job
        with self._db() as db:
            sub = db.execute(
                select(
                    Submission.extracted_text, Submission.body_text, Submission.objective_answers
                ).where(Submission.id == sid, Submission.assignment_id == job.assignment_id)
            ).one_or_none()  # no student_id: prompts know submissions by ID only (C12)
            if sub is None:
                return None
            title = db.scalar(select(Assignment.title).where(Assignment.id == job.assignment_id))
            rows = db.execute(
                select(
                    RubricCriterion.id,
                    RubricCriterion.label,
                    RubricCriterion.max_points,
                    RubricCriterion.kind,
                )
                .where(RubricCriterion.assignment_id == job.assignment_id)
                .order_by(RubricCriterion.position)
            ).all()
            key_rows = db.execute(
                select(AnswerKey.criterion_id, AnswerKey.content, AnswerKey.expected)
                .where(AnswerKey.assignment_id == job.assignment_id)
                .order_by(AnswerKey.version)  # the newest wins below
            ).all()  # RLS: approved keys only (0003 grading policy)
            criteria = [
                assembler.Criterion(r.id, r.label, Decimal(r.max_points))
                for r in rows
                if r.kind == "open"
            ]
            excerpts = self._search(db, title or "", criteria) if criteria else []
        marks = objective.mark(  # C20: no model sees objective answers
            [
                objective.ObjectiveCriterion(r.id, Decimal(r.max_points))
                for r in rows
                if r.kind == "objective"
            ],
            {k.criterion_id: k.expected for k in key_rows},
            sub.objective_answers,
        )
        return _Loaded(
            title or "",
            sub.extracted_text or sub.body_text or "",
            criteria,
            {k.criterion_id: k.content for k in key_rows},
            marks,
            excerpts,
        )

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
        if loaded is None or not (loaded.criteria or loaded.marks.scores):
            return self._deny("E_NOT_FOUND", sid)
        if loaded.marks.unmarkable:
            return self._store_unmarkable(sid, loaded)

        prompt = assembler.grader_prompt(
            assignment_title=loaded.title,
            criteria=loaded.criteria,
            answer_keys=loaded.keys,
            submission_id=sid,
            submission_text=loaded.text,
            excerpts=loaded.excerpts,
        )
        rows, checks, grader_error = [], [], False
        for attempt in range(1, config.ATTEMPTS + 1):  # C19: independent calls
            if not loaded.criteria:  # objective-only: nothing for a model to read
                checks.append(
                    validator.Check(
                        "accepted",
                        None,
                        dict(loaded.marks.scores),
                        sum(loaded.marks.scores.values(), Decimal(0)),
                    )
                )
                rows.append(self._row(sid, attempt, None, checks[-1], "none", "code"))
                continue
            try:
                out = grader.run(self._client, prompt, ctx)
                check = validator.check(
                    out.structured,
                    loaded.criteria,
                    loaded.text,
                    objective=loaded.marks.scores,
                    key_texts=loaded.keys.values(),
                )
                model_id = out.model_id
            except (Paused, BudgetExceeded):
                raise  # the harness stops the run
            except Exception:
                log.exception("grader call failed (attempt %d)", attempt)
                grader_error = True
                check, model_id, out = validator.Check("rejected", "grader_error"), "none", None
            checks.append(check)
            rows.append(self._row(sid, attempt, out, check, model_id, prompt.prompt_version))

        accepted = [c for c in checks if c.status == "accepted"]
        cited = citations.Checked()
        if len(accepted) == len(checks):  # otherwise an instructor grades it by hand
            cited = citations.check(self._client, loaded.text, sid, ctx, self._db)
        if cited.flagged:
            rows[0]["flags"]["citation_not_supported"] = True
        self._save(sid, rows, checks, excerpts=len(loaded.excerpts), cited=cited)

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
            "citation_verdicts": cited.verdicts,
        }

    def _save(self, sid, rows, checks, *, excerpts: int, cited: citations.Checked) -> None:
        with self._db() as db:
            db.execute(insert(GradingResult), rows)
            for verdict in cited.rows:
                values = {"id": uuid4(), "result_id": rows[0]["id"], **verdict}
                db.execute(insert(CitationVerdict.__table__).inline().values(values))
            self._audit(
                db,
                "allowed",
                sid=sid,
                summary={
                    "result_ids": [r["id"] for r in rows],
                    "validator_status": [c.status for c in checks],
                    "reasons": [c.reason for c in checks],
                    "excerpts": excerpts,
                    "citation_verdicts": cited.verdicts,
                },
            )
        for r in rows:
            self.result_submission[str(r["id"])] = str(sid)

    def _store_unmarkable(self, sid: UUID, loaded: _Loaded) -> dict:
        check = validator.Check("rejected", "objective_key_missing")
        rows = [
            self._row(sid, attempt, None, check, "none", "code")
            for attempt in range(1, config.ATTEMPTS + 1)
        ]
        self._save(sid, rows, [check] * len(rows), excerpts=0, cited=citations.Checked())
        return {
            "submission_id": str(sid),
            "result_ids": [str(r["id"]) for r in rows],
            "totals": [None] * len(rows),
            "validator_status": ["rejected"] * len(rows),
            "disagreement": False,
            "grader_error": False,
            "citation_verdicts": [],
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
            "flags": dict.fromkeys(sorted(check.flags), True),
        }
