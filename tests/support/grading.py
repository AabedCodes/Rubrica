"""Start and review grading runs in one process (C5): web route -> grading agent -> MCP server
-> PostgreSQL, on FakeLLM, and web route -> release service. Synthetic data only."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import delete, insert, text
from starlette.testclient import TestClient

from backend.agents.grading import citations, service
from backend.app import internal
from backend.db import SessionContext
from backend.db.models import AnswerKey, Assignment, RubricCriterion, Submission
from backend.fetcher import service as fetcher
from backend.fetcher.transport import FetchResult
from backend.identity import tokens
from backend.llm import fake
from backend.release import grades
from backend.release import service as release_service
from tests.support import mcp
from tests.support.api_clients import make_client
from tests.support.chat import VECTOR
from tests.support.instructor import RELEASE_KEY, ask_release


class Grading:
    """`subs` maps a student's name to their submission. The assignment has one open criterion
    (4 points) and one objective criterion (1 point, answer B)."""

    def __init__(self, world, monkeypatch, assignment: UUID, criteria: dict, subs: dict) -> None:
        self.world, self.assignment = world, assignment
        self.criteria, self.subs = criteria, subs
        self.handed_over: list[dict] = []
        self.llm = fake.FakeLLM("grading_run")
        monkeypatch.setattr(fake, "_installed", self.llm)
        monkeypatch.setattr(tokens, "_pepper", lambda: b"CANARY-T19-c5a8")
        monkeypatch.setattr(internal, "_post", self._post)
        roles = ("rubrica_web", "rubrica_mcp", "rubrica_grading", "rubrica_release")
        mcp.services(monkeypatch, *roles, "rubrica_fetch", "rubrica_ingest")
        self.pages: dict[str, str] = {}  # URL -> page text; any other URL is blocked
        self.fetched: list[str] = []
        monkeypatch.setattr(fetcher, "fetch_citation", self._web)
        monkeypatch.setattr(citations, "fetch", self._fetch)
        self.emails: list = []
        monkeypatch.setattr(grades, "mailpit_sender", lambda: self.emails.append)
        self.release_headers = {"X-Service-Auth": RELEASE_KEY}
        self.release = TestClient(release_service.create_app(RELEASE_KEY.encode()))
        self.client = make_client(world, "instructor1")

    def _web(self, url: str) -> FetchResult:
        self.fetched.append(url)
        if url in self.pages:
            return FetchResult("fetched", url, "test", self.pages[url])
        return FetchResult("blocked", reason="non_public_address")

    @staticmethod
    def _fetch(url: str, submission_id: UUID, ctx) -> UUID:
        run = SessionContext("grading_run", course_id=ctx.course_id, run_id=ctx.on_behalf_of)
        return UUID(fetcher.record_citation(url, submission_id, run)["snapshot_id"])

    def _post(self, url: str, body: dict, secret: str, _timeout: int) -> dict:
        if secret == "service_auth_release":  # noqa: S105 (a name)
            return ask_release(self.release, url, body, RELEASE_KEY)
        assert (url, secret) == ("http://grading-agent:8000/runs", "service_auth_web")
        self.handed_over.append(body)
        run = service.RunRequest.model_validate(body)
        service.execute(
            run.job(), run.token, transport_factory=mcp.asgi_transport, embed=lambda _text: VECTOR
        )
        return {"status": "started"}

    def start(self):
        return self.client.post(f"/assignments/{self.assignment}/grading-runs")

    def review(self) -> dict[str, dict]:
        """Student name -> review row."""
        rows = self.client.get(f"/assignments/{self.assignment}/proposed-grades").json
        return {r["student"]["display_name"]: r for r in rows}

    def approve(self, *names: str, changes: dict | None = None):
        rows = self.review()
        body = {"proposed_grade_ids": [rows[n]["id"] for n in names]}
        if changes is not None:
            body["score_changes"] = {rows[n]["id"]: scores for n, scores in changes.items()}
        return self.client.post("/proposed-grades/approve", body)

    def statuses(self) -> dict[str, str]:
        return {name: row["status"] for name, row in self.review().items()}

    def sql(self, query: str, **params) -> list:
        with self.world.owner.begin() as conn:
            result = conn.execute(text(query), {"a": self.assignment, **params})
            return [tuple(r) for r in result] if result.returns_rows else []


@contextmanager
def gradable_assignment(world, monkeypatch, bodies: dict[str, str]):
    """A published course 1 assignment with one submission per student in `bodies`."""
    ids, assignment = world.ids, uuid4()
    criteria = {"open": uuid4(), "objective": uuid4()}
    subs = {name: uuid4() for name in bodies}
    with world.owner.begin() as conn:
        conn.execute(
            insert(Assignment).values(
                id=assignment,
                course_id=ids["course1"],
                title="Graded by a run",
                instructions="",
                status="published",
                due_at=datetime.now(UTC),
                created_by=ids["instructor1"],
            )
        )
        for position, (kind, points) in enumerate((("open", 4), ("objective", 1))):
            conn.execute(
                insert(RubricCriterion).values(
                    id=criteria[kind],
                    assignment_id=assignment,
                    label=kind,
                    max_points=points,
                    kind=kind,
                    position=position,
                )
            )
            conn.execute(
                insert(AnswerKey).values(
                    assignment_id=assignment,
                    criterion_id=criteria[kind],
                    content="Synthetic key",
                    expected={"type": "choice", "value": "B"} if kind == "objective" else None,
                    status="approved",
                    approved_by=ids["instructor1"],
                )
            )
        for name, body in bodies.items():
            conn.execute(
                insert(Submission).values(
                    id=subs[name],
                    assignment_id=assignment,
                    student_id=ids[name],
                    body_text="Visible answer.",
                    extracted_text=body,
                    objective_answers={str(criteria["objective"]): "b"},
                    sha256="test",
                )
            )
    grading = Grading(world, monkeypatch, assignment, criteria, subs)
    try:
        yield grading
    finally:
        runs = "(SELECT id FROM grading_runs WHERE assignment_id = :a)"
        mine = "(SELECT id FROM submissions WHERE assignment_id = :a)"
        grading.sql(f"DELETE FROM proposed_grades WHERE submission_id IN {mine}")  # noqa: S608
        grading.sql(f"DELETE FROM manual_queue WHERE submission_id IN {mine}")  # noqa: S608
        snapshots = f"(SELECT id FROM web_snapshots WHERE submission_id IN {mine})"  # noqa: S608
        grading.sql(f"DELETE FROM citation_verdicts WHERE snapshot_id IN {snapshots}")  # noqa: S608
        grading.sql(f"DELETE FROM web_snapshots WHERE submission_id IN {mine}")  # noqa: S608
        for table in ("grading_results", "orchestrator_transcripts", "capability_tokens"):
            grading.sql(f"DELETE FROM {table} WHERE run_id IN {runs}")  # noqa: S608
        for table in ("grading_runs", "submissions", "answer_keys", "rubric_criteria"):
            grading.sql(f"DELETE FROM {table} WHERE assignment_id = :a")  # noqa: S608
        with world.owner.begin() as conn:
            conn.execute(delete(Assignment).where(Assignment.id == assignment))
