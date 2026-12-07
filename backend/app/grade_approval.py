"""Web half of `POST /proposed-grades/approve` (D3, process 7; R10, C05, C28, C36).

The route verifies the instructor's re-authentication, then calls
`approve_grades`. That marks the grades `approved` as `rubrica_web` (the 0003
policy allows only `pending -> approved` with `approved_by` set to the
session user), then asks the release service to release them with the
instructor's score changes. The release service re-checks re-authentication,
the course and every score in its own transaction (migration 0011).

The two steps are separate transactions, because they run as different
database roles. If the release is refused, the grades stay `approved` by this
instructor and nothing is visible to students. Calling `approve_grades` again
with the same IDs (for example after re-authenticating) is a safe retry: grades
already approved by this instructor are accepted as they are.
"""

from collections.abc import Callable, Mapping, Sequence
from uuid import UUID

from sqlalchemy import func, select, update

from backend.db import SessionContext, session
from backend.db.models import ProposedGrade
from backend.release.grades import GradeRelease, ReleaseOutcome, ReleaseRefused

_ROLE = "rubrica_web"
MAX_BATCH = 200  # a whole assignment's grades in one request

Release = Callable[..., ReleaseOutcome]


def approve_grades(
    context: SessionContext,
    session_id: UUID,
    proposed_grade_ids: Sequence[UUID],
    score_changes: Mapping[UUID, Mapping[str, object]] | None = None,
    *,
    release: Release,
) -> dict:
    """Approve and release grades, all or nothing. Returns `{"released": n}`.

    `release` is the client for the release service's
    `POST /internal/release-grades`, called as
    `release(context, session_id, [GradeRelease, ...])`. The web container
    holds only `rubrica_web`, so it can't run the release itself. A refusal is
    raised as `ReleaseRefused` with a §10.1 code.
    """
    if context.actor_kind != "instructor" or context.course_id is None:
        raise ReleaseRefused("not_found")
    ids = list(proposed_grade_ids)
    changes = dict(score_changes or {})
    if not 0 < len(ids) <= MAX_BATCH or len(set(ids)) != len(ids) or not set(changes) <= set(ids):
        raise ReleaseRefused("invalid_request")

    with session(_ROLE, context) as db:
        rows = db.execute(
            select(
                ProposedGrade.id,
                ProposedGrade.status,
                ProposedGrade.approved_by,
                ProposedGrade.flags,
            ).where(ProposedGrade.id.in_(ids))
        ).all()
        found = {row.id: row for row in rows}
        # RLS hides other courses' grades, so a missing ID is `not_found`, the
        # same answer as a grade that doesn't exist.
        if set(found) != set(ids):
            raise ReleaseRefused("not_found")
        for row in rows:
            ready = row.status == "pending" or (
                row.status == "approved" and row.approved_by == context.user_id
            )
            if not ready:
                raise ReleaseRefused("not_found")
            # C36, §10.2: a flagged grade can only be approved on its own.
            if len(ids) > 1 and row.flags:
                raise ReleaseRefused("invalid_request")
        pending = [row.id for row in rows if row.status == "pending"]
        if pending:
            approved = db.execute(
                update(ProposedGrade)
                .where(ProposedGrade.id.in_(pending), ProposedGrade.status == "pending")
                .values(
                    status="approved",
                    approved_by=context.user_id,
                    approved_at=func.statement_timestamp(),
                )
                .returning(ProposedGrade.id)
            ).all()
            if len(approved) != len(pending):  # changed by someone else meanwhile
                raise ReleaseRefused("not_found")

    items = [GradeRelease(grade_id, dict(changes.get(grade_id, {}))) for grade_id in ids]
    outcome = release(context, session_id, items)
    return {"released": len(outcome.released)}
