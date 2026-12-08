"""HTTP front of the grading agent: POST /runs from the web app only (C5; process 1 -> 2).

A run is accepted at once and works in a background thread, one at a time. The run token
arrives in the request and stays in memory, so no usable token is ever stored. If this
container restarts, the run is lost and a new one grades whatever is left.
"""

import logging
from threading import Lock, Thread
from uuid import UUID

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select, text

from backend.agents.grading.local_tools import GradingJob
from backend.agents.grading.orchestrator import ACTOR, ROLE, run_grading
from backend.common import audit
from backend.common.service import create_service, serve
from backend.db.models import CapabilityToken, CourseControl
from backend.db.session import SessionContext, session
from backend.identity import tokens
from backend.llm.client import get_client
from backend.llm.errors import BudgetExceeded, Paused
from backend.llm.guards import ModelCallRecord

log = logging.getLogger(__name__)

_busy = Lock()


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    course_id: UUID
    assignment_id: UUID
    token: str = Field(repr=False)

    def job(self) -> GradingJob:
        return GradingJob(self.run_id, self.course_id, self.assignment_id)


class RunGuards:
    """The pause flags (C30), the course's daily token budget (C10) and the audit log (§8) for
    one run's model calls. A revoked run
    token counts as paused, so a quick resume doesn't revive the run."""

    def __init__(self, job: GradingJob) -> None:
        self._run_id = job.run_id
        self._context = SessionContext("grading_run", course_id=job.course_id, run_id=job.run_id)

    def raise_if_paused(self, course_id: UUID | None) -> None:
        with session(ROLE, self._context) as db:
            flags = dict(
                db.execute(
                    select(CourseControl.course_id, CourseControl.agents_paused).where(
                        or_(CourseControl.course_id.is_(None), CourseControl.course_id == course_id)
                    )
                ).all()
            )
            live = db.scalar(
                select(CapabilityToken.id)
                .where(CapabilityToken.run_id == self._run_id, CapabilityToken.revoked_at.is_(None))
                .limit(1)
            )
        known = None in flags and course_id in flags and live is not None
        if not known or any(flags.values()):  # fail closed
            raise Paused("agents are paused")

    def reserve(self, _course_id: UUID | None, _role: str, max_output_tokens: int) -> int:
        with session(ROLE, self._context) as db:
            held = db.scalar(text("SELECT public.reserve_budget(:n)"), {"n": max_output_tokens})
        if not held:
            raise BudgetExceeded("budget exceeded")
        return max_output_tokens

    def settle(
        self, _course_id: UUID | None, reserved: int, input_tokens: int, output_tokens: int
    ) -> None:
        with session(ROLE, self._context) as db:
            db.execute(
                text("SELECT public.settle_budget(:held, :spent)"),
                {"held": reserved, "spent": input_tokens + output_tokens},
            )

    def model_call(self, record: ModelCallRecord) -> None:
        with session(ROLE, self._context) as db:
            audit.append(
                db,
                actor_kind="agent",
                actor_id=record.actor_id,
                action="model_call",
                decision=record.decision,
                on_behalf_of=record.on_behalf_of,
                course_id=record.course_id,
                args={
                    "role": record.role,
                    "input_sha256": record.input_sha256,
                    "input_tokens": record.input_tokens,
                    "output_tokens": record.output_tokens,
                },
                reason_code=record.reason_code,
                model_id=record.model_id,
                prompt_version=record.prompt_version,
            )


def execute(job: GradingJob, token: str, **options) -> str:
    """Run it and record how it ended. Returns the run's final status."""
    outcome = "failed"
    try:
        guards = RunGuards(job)
        client = get_client(controls=guards, budget=guards, audit=guards)
        outcome = run_grading(job, token, client=client, **options).outcome
    except Exception:
        log.exception("grading run %s failed", job.run_id)
    context = SessionContext("grading_run", course_id=job.course_id, run_id=job.run_id)
    with session(ROLE, context) as db:
        if outcome == "failed":
            tokens.revoke_for(db, run_id=job.run_id, actor_id=ACTOR)
        db.execute(
            text("SELECT public.end_grading_run(:id, :outcome)"),
            {"id": job.run_id, "outcome": outcome},
        )
    return outcome


def _work(job: GradingJob, token: str) -> None:
    try:
        execute(job, token)
    except Exception:
        log.exception("could not record the end of run %s", job.run_id)
    finally:
        _busy.release()


def create_app(service_key: bytes) -> FastAPI:
    app = create_service(ACTOR, service_key)

    @app.post("/runs")
    def start(body: RunRequest) -> JSONResponse:
        if not _busy.acquire(blocking=False):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        try:
            Thread(target=_work, args=(body.job(), body.token), daemon=True).start()
        except RuntimeError:
            _busy.release()
            raise
        return JSONResponse({"status": "started"}, status_code=202)

    return app


if __name__ == "__main__":
    serve(create_app, "service_auth_web")
