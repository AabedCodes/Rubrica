"""Grading agent harness and orchestrator, process 2.1 (C4; R1, R8, C30, C21, C34).

run_grading() runs one grading run end to end:

1. the orchestrator loop (prompts/orchestrator.md) with five tools: three MCP tools
   (list_run_submissions, store_proposed_grade, send_to_manual_queue; the run token goes
   only in the Authorization header) and the local grade_submission;
2. after every step, the orchestrator's message list goes to orchestrator_transcripts.
   By design it holds no student text (T-04 evidence);
3. when the loop ends, hits a limit, or the course is paused, the harness (not the model)
   sends every submission without a stored proposed grade to the manual queue, writes an
   audit row and revokes the run token. It queues them through the database, because a
   pause makes the MCP server refuse the token (C30).

After a crash nothing is queued: a new run picks up what is left.
"""

import logging
from dataclasses import asdict, dataclass, field, is_dataclass

from sqlalchemy import insert, text

from backend.agents.common.context import AgentContext
from backend.agents.common.loop import LimitHit, run_loop
from backend.agents.common.mcp_tools import ToolListChanged, TransportFactory, load_mcp_tools
from backend.agents.common.prompts import load_prompt
from backend.agents.grading import config
from backend.agents.grading.local_tools import GradeSubmission, GradingJob
from backend.common import audit
from backend.db.models import OrchestratorTranscript
from backend.db.session import SessionContext, session
from backend.identity import tokens
from backend.llm.client import get_client
from backend.llm.errors import BudgetExceeded, Paused
from backend.retrieval.search import Embed

log = logging.getLogger(__name__)

ROLE = "rubrica_grading"
ACTOR = "grading-agent"
DEFAULT_MCP_URL = "http://mcp-server:8000/mcp"
QUEUE_REASON = {
    "finished": "grader_error",  # the model ended without handling it
    "step_limit": "step_limit",
    "time_limit": "step_limit",
    "budget_exceeded": "budget_exceeded",
    "paused": "paused",
    "tool_list_changed": "grader_error",
}


@dataclass
class RunReport:
    outcome: str  # finished | step_limit | time_limit | budget_exceeded | paused | failed
    steps: int
    submissions: int
    stored: set[str] = field(default_factory=set)
    queued: set[str] = field(default_factory=set)  # by the model or the harness
    token_revoked: bool = False


class _Tracked:
    """Passes calls through and records which submissions ended stored or queued."""

    def __init__(self, inner, report: RunReport, grade: GradeSubmission) -> None:
        self.spec = inner.spec
        self._inner = inner
        self._report = report
        self._grade = grade

    def run(self, arguments: dict, ctx: AgentContext) -> dict:
        result = self._inner.run(arguments, ctx)
        name = self.spec.name
        if name == "store_proposed_grade" and "proposed_grade_id" in result:
            first = (arguments.get("result_ids") or [None])[0]
            sid = self._grade.result_submission.get(str(first))
            if sid:
                self._report.stored.add(sid)
        elif name == "send_to_manual_queue" and "queue_id" in result:
            self._report.queued.add(str(arguments.get("submission_id")))
        return result


def _plain(value):
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def run_grading(
    job: GradingJob,
    token: str,
    *,
    client=None,
    mcp_url: str = DEFAULT_MCP_URL,
    transport_factory: TransportFactory | None = None,
    embed: Embed | None = None,
) -> RunReport:
    client = client or get_client()
    db_ctx = SessionContext("grading_run", course_id=job.course_id, run_id=job.run_id)
    with session(ROLE, db_ctx) as db:
        submission_ids = [
            str(s) for s in db.scalars(text("SELECT public.run_ungraded_submissions()"))
        ]
    system, version = load_prompt("orchestrator")
    report = RunReport(outcome="finished", steps=0, submissions=len(submission_ids))

    def write_transcript(step: int, messages: list[dict], _out) -> None:
        with session(ROLE, db_ctx) as db:
            db.execute(
                insert(OrchestratorTranscript).values(
                    run_id=job.run_id, step=step, messages=_plain(messages)
                )
            )
        report.steps = step + 1

    ctx = AgentContext(
        actor_id=ACTOR,
        course_id=job.course_id,
        on_behalf_of=job.run_id,
        prompt_version=version,
        mcp_url=mcp_url,
        token=token,
        on_step=write_transcript,
    )
    grade = GradeSubmission(client, job, embed=embed)
    messages = [{"role": "user", "content": f"Grade every submission of run {job.run_id}."}]

    try:
        mcp = load_mcp_tools(ctx, config.MCP_TOOLS, transport_factory=transport_factory)
        tools = {name: _Tracked(tool, report, grade) for name, tool in mcp.items()}
        tools["grade_submission"] = grade
        run_loop(
            client=client,
            role="orchestrator",
            system=system,
            messages=messages,
            tools=tools,
            limits=config.limits_for(len(submission_ids)),
            ctx=ctx,
        )
    except LimitHit as hit:
        report.outcome = "step_limit" if hit.reason == "steps" else "time_limit"
    except Paused:
        report.outcome = "paused"
    except BudgetExceeded:
        report.outcome = "budget_exceeded"
    except ToolListChanged:
        report.outcome = "tool_list_changed"  # its audit row raises an alert (0017)
    except Exception:
        report.outcome = "failed"
        raise
    finally:
        _finish(job, report, submission_ids, db_ctx)
    return report


def _finish(job, report: RunReport, submission_ids, db_ctx) -> None:
    """The harness's own clean-up: never decided by the model."""
    reason = QUEUE_REASON.get(report.outcome)
    with session(ROLE, db_ctx) as db:
        if reason:
            left = db.scalars(
                text("SELECT public.queue_run_leftovers(CAST(:ids AS uuid[]), :reason)"),
                {"ids": submission_ids, "reason": reason},
            )
            report.queued.update(str(s) for s in left)
        audit.append(
            db,
            actor_kind="agent",
            actor_id=ACTOR,
            action="grading_run_end",
            decision="allowed",
            on_behalf_of=job.run_id,
            course_id=job.course_id,
            reason_code=report.outcome,
            result_summary={
                "submissions": report.submissions,
                "stored": len(report.stored),
                "queued": len(report.queued),
                "steps": report.steps,
            },
        )
        report.token_revoked = tokens.revoke_for(db, run_id=job.run_id, actor_id=ACTOR) > 0
