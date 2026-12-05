"""Send committed grade-release notifications to the roster via Mailpit (D3, C08)."""

from collections.abc import Mapping, Sequence
from uuid import UUID

from sqlalchemy import text

from backend.db import SessionContext, session
from backend.release.grades import Score, release_grades
from backend.sinks.grade_email import build_grade_email, send_grade_email

_RECIPIENT = text("SELECT * FROM public.release_notification(:grade_id, :session_id)")
_MARK_SENT = text("SELECT public.mark_release_notification_sent(:grade_id, :session_id)")


def release_and_notify(
    context: SessionContext,
    session_id: UUID,
    grade_ids: Sequence[UUID],
    *,
    base_url: str,
    score_changes: Mapping[UUID, Mapping[UUID, Score]] | None = None,
) -> int:
    """Release first, then deliver each pending message once per recorded delivery.

    Retrying the same approval can deliver messages left pending after an SMTP error.
    SMTP and PostgreSQL cannot share a transaction. If delivery succeeds but recording it
    fails, the retry can resend with the same Message-ID.
    """
    released = release_grades(context, session_id, grade_ids, score_changes)
    for grade_id in grade_ids:
        with session("rubrica_release", context) as db:
            params = {"grade_id": grade_id, "session_id": session_id}
            recipient = db.execute(_RECIPIENT, params).mappings().one_or_none()
            if recipient is None:
                continue
            message = build_grade_email(**recipient, base_url=base_url)
            message["Message-ID"] = f"<grade-release-{grade_id}@rubrica.example.edu>"
            send_grade_email(message, smtp_host="mailpit")
            if not db.scalar(_MARK_SENT, params):
                raise RuntimeError("Mailpit delivery could not be recorded")
    return released
