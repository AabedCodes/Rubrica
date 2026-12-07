"""Process 7, the release service: the only way to release, publish or change a grade (C05).

POST /internal/<action> from the web app only, with service_auth_release. No agent container
holds that secret. Each action re-reads the instructor's enrollment and re-authentication
from the database (C28), so a request body can't claim either.
"""

from collections.abc import Callable
from uuid import UUID

from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from backend.common.service import create_service, serve
from backend.db.session import SessionContext
from backend.release import grades, publication
from backend.release.grades import GradeRelease, ReleaseRefused

STATUS = {"invalid_request": 400, "reauth_required": 401, "not_found": 404}


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    course_id: UUID
    session_id: UUID

    def caller(self) -> tuple[SessionContext, UUID]:
        return SessionContext("instructor", self.user_id, self.course_id), self.session_id


class _Item(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposed_grade_id: UUID
    overrides: dict[str, float] = {}


class ReleaseGrades(_Body):
    items: list[_Item]


class Decide(_Body):
    proposal_id: UUID
    accept: bool


class ManualGrade(_Body):
    queue_id: UUID
    scores: dict[str, float]


class OnAssignment(_Body):
    assignment_id: UUID


class OnDraft(_Body):
    draft_id: UUID


class OnMaterial(_Body):
    material_id: UUID


def _published(function, *args) -> dict:
    try:
        if not function(*args):
            raise ReleaseRefused("not_found")
    except PermissionError:
        raise ReleaseRefused("reauth_required") from None
    return {"status": "published"}


def _answer(run: Callable[[], object]) -> JSONResponse:
    try:
        return JSONResponse(jsonable_encoder(run()))
    except ReleaseRefused as refused:
        return JSONResponse({"error": refused.code}, status_code=STATUS[refused.code])


def create_app(service_key: bytes) -> FastAPI:
    app = create_service("release", service_key)

    @app.post("/internal/release-grades")
    def release_grades(body: ReleaseGrades) -> JSONResponse:
        items = [GradeRelease(i.proposed_grade_id, i.overrides) for i in body.items]
        return _answer(lambda: grades.release_grades(*body.caller(), items))

    @app.post("/internal/decide-grade-change")
    def decide(body: Decide) -> JSONResponse:
        return _answer(
            lambda: grades.decide_grade_change(*body.caller(), body.proposal_id, accept=body.accept)
        )

    @app.post("/internal/record-manual-grade")
    def manual(body: ManualGrade) -> JSONResponse:
        return _answer(
            lambda: {
                "proposed_grade_id": grades.record_manual_grade(
                    *body.caller(), body.queue_id, body.scores
                )
            }
        )

    @app.post("/internal/accept-answer-keys")
    def accept_keys(body: OnAssignment) -> JSONResponse:
        return _answer(
            lambda: {"accepted": grades.accept_answer_keys(*body.caller(), body.assignment_id)}
        )

    @app.post("/internal/accept-draft")
    def accept_draft(body: OnDraft) -> JSONResponse:
        return _answer(lambda: grades.accept_key_draft(*body.caller(), body.draft_id))

    @app.post("/internal/publish-assignment")
    def publish_assignment(body: OnAssignment) -> JSONResponse:
        return _answer(
            lambda: _published(publication.publish_assignment, *body.caller(), body.assignment_id)
        )

    @app.post("/internal/publish-material")
    def publish_material(body: OnMaterial) -> JSONResponse:
        return _answer(
            lambda: _published(publication.publish_material, *body.caller(), body.material_id)
        )

    return app


if __name__ == "__main__":
    serve(create_app, "service_auth_release")
