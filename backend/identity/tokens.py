"""Capability tokens for agents (E5; C21, C32, R6; 01-interfaces.md §4.2).

Agents never get a user's session. The web app (or the grading harness) mints one opaque
token per agent job; the MCP server (process 6) verifies it on every request (TB-8).

- mint():       web, inside its own transaction as rubrica_web in a system context
- verify():     MCP server; opens its own rubrica_mcp transactions
- revoke_for(): web (logout, pause) or the grading harness (run end)

Only HMAC-SHA256(pepper, token) is stored; the raw token is returned once and never
logged or audited. TokenMaskFilter masks anything shaped like a token in log records.
"""

import hashlib
import hmac
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import insert, or_, select, text, update

from backend.common import audit
from backend.db.models import CapabilityToken, CourseControl
from backend.db.session import SessionContext, session

Kind = Literal["student_delegate", "instructor_delegate", "grading_run"]
AUDIENCE = "mcp-server"
PEPPER_PATH = Path("/run/secrets/token_pepper")

# 01-interfaces.md §5: which tools each kind of token may call. A token can be minted with a
# subset of these scopes, never with more.
SCOPES: dict[str, frozenset[str]] = {
    "student_delegate": frozenset({"search_course_material", "get_my_feedback", "open_appeal"}),
    "instructor_delegate": frozenset(
        {
            "search_course_material",
            "get_assignment",
            "list_appeals",
            "draft_assignment",
            "draft_answer_key",
            "propose_grade_change",
        }
    ),
    "grading_run": frozenset(
        {"list_run_submissions", "store_proposed_grade", "send_to_manual_queue"}
    ),
}
DELEGATE_TTL = timedelta(minutes=10)  # §4.2; also the maximum for delegate tokens
GRADING_MAX_TTL = timedelta(hours=4)  # starting value: a run's length plus 5 minutes fits

TOKEN_SHAPE = re.compile(r"^[A-Za-z0-9_-]{43}$")  # token_urlsafe(32)
_TOKEN_IN_TEXT = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])")
_BEARER = re.compile(r"(?i)(bearer\s+)\S+")
MASK = "[token]"


@cache
def _pepper() -> bytes:
    """The token pepper Docker secret (web and mcp-server only)."""
    value = PEPPER_PATH.read_bytes().strip()
    if not value:
        raise ValueError("empty token pepper")
    return value


def token_hash(raw: str) -> str:
    return hmac.new(_pepper(), raw.encode("ascii"), hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class TokenContext:
    """What the MCP server learns from a valid token. Holds no raw token."""

    token_id: UUID
    kind: Kind
    subject_id: UUID | None
    course_id: UUID
    run_id: UUID | None
    assignment_id: UUID | None
    scopes: frozenset[str]
    expires_at: datetime

    def session_context(self) -> SessionContext:
        """The RLS context the MCP server sets for this token's queries (C21, C31)."""
        match self.kind:
            case "student_delegate":
                return SessionContext("student", self.subject_id, self.course_id)
            case "instructor_delegate":
                return SessionContext("instructor", self.subject_id, self.course_id)
            case _:
                return SessionContext("grading_run", course_id=self.course_id, run_id=self.run_id)


def _now() -> datetime:
    return datetime.now(UTC)


def _context_course(db) -> UUID | None:
    """The transaction's RLS course. Audit rows must carry exactly this course (0003 policy)."""
    value = db.execute(text("SELECT current_setting('rubrica.course_id', true)")).scalar()
    return UUID(value) if value else None


def mint(
    db,
    kind: Kind,
    *,
    course_id: UUID,
    subject_id: UUID | None = None,
    run_id: UUID | None = None,
    assignment_id: UUID | None = None,
    scopes: set[str] | frozenset[str] | list[str] | None = None,
    ttl: timedelta | None = None,
    actor_id: str = "web",
    now: datetime | None = None,
) -> str:
    """Store a new token's hash in the caller's transaction and return the raw token once.

    `db` is the web app's session as rubrica_web in a system context whose course is the
    token's course: SessionContext("system", course_id=course_id). Scopes default to the
    kind's full set; asking for any scope outside it raises (no student token can ever hold
    store_proposed_grade).
    """
    if kind not in SCOPES:
        raise ValueError("unknown token kind")
    allowed = SCOPES[kind]
    granted = allowed if scopes is None else frozenset(scopes)
    if not granted or not granted <= allowed:
        raise ValueError("requested scopes are not allowed for this token kind")
    if kind == "grading_run":
        if subject_id is not None or run_id is None or assignment_id is None:
            raise ValueError("grading_run tokens need run_id and assignment_id, no subject")
        if ttl is None or not timedelta(0) < ttl <= GRADING_MAX_TTL:
            raise ValueError("grading_run tokens need a ttl up to GRADING_MAX_TTL")
    else:
        if subject_id is None or run_id is not None or assignment_id is not None:
            raise ValueError("delegate tokens need a subject and no run")
        ttl = DELEGATE_TTL if ttl is None else ttl
        if not timedelta(0) < ttl <= DELEGATE_TTL:
            raise ValueError("delegate tokens last at most DELEGATE_TTL")

    if _context_course(db) != course_id:
        raise ValueError("mint in a transaction whose RLS course is the token's course")

    raw = secrets.token_urlsafe(32)
    token_id = uuid4()
    db.execute(
        insert(CapabilityToken.__table__).values(
            id=token_id,
            token_hash=token_hash(raw),
            kind=kind,
            subject_id=subject_id,
            course_id=course_id,
            run_id=run_id,
            assignment_id=assignment_id,
            scopes=sorted(granted),
            audience=AUDIENCE,
            expires_at=(now or _now()) + ttl,
        )
    )
    audit.append(
        db,
        actor_kind="system",
        actor_id=actor_id,
        action="mint_token",
        decision="allowed",
        on_behalf_of=subject_id or run_id,
        course_id=course_id,
        args={"kind": kind, "scopes": sorted(granted), "ttl_seconds": int(ttl.total_seconds())},
        result_summary={"token_id": token_id},
    )
    return raw


def verify(raw: str | None, *, audience: str, now: datetime | None = None) -> TokenContext | None:
    """Return the token's context, or None for any reason (callers answer E_AUTH).

    Refuses: wrong audience, unknown, revoked or expired tokens, a paused course and the
    global kill switch (C30). Runs as rubrica_mcp: the token lookup needs a system context,
    the pause flags need the token's own context, so it uses two short transactions. If a
    pause row can't be read, the token is refused (fail closed).
    """
    if audience != AUDIENCE or not raw or not TOKEN_SHAPE.match(raw):
        return None
    with session("rubrica_mcp", SessionContext("system")) as db:
        row = db.execute(
            select(CapabilityToken).where(CapabilityToken.token_hash == token_hash(raw))
        ).scalar_one_or_none()
        if row is None:
            return None
        ctx = TokenContext(
            token_id=row.id,
            kind=row.kind,
            subject_id=row.subject_id,
            course_id=row.course_id,
            run_id=row.run_id,
            assignment_id=row.assignment_id,
            scopes=frozenset(row.scopes),
            expires_at=row.expires_at,
        )
        if row.audience != AUDIENCE or row.revoked_at is not None:
            return None
    if (now or _now()) >= ctx.expires_at:
        return None

    with session("rubrica_mcp", ctx.session_context()) as db:
        flags = {
            course: paused
            for course, paused in db.execute(
                select(CourseControl.course_id, CourseControl.agents_paused).where(
                    or_(CourseControl.course_id.is_(None), CourseControl.course_id == ctx.course_id)
                )
            )
        }
    if None not in flags or ctx.course_id not in flags or any(flags.values()):
        return None
    return ctx


def revoke_for(
    db,
    *,
    user_id: UUID | None = None,
    run_id: UUID | None = None,
    course_id: UUID | None = None,
    actor_id: str = "web",
) -> int:
    """Revoke live tokens in the caller's transaction; return how many were revoked.

    user_id: all of that user's delegate tokens (logout). run_id: the run's token (run end;
    the grading harness calls this in its own grading_run context). course_id: every token
    for the course (pause). Exactly one must be given.
    """
    given = [v for v in (user_id, run_id, course_id) if v is not None]
    if len(given) != 1:
        raise ValueError("give exactly one of user_id, run_id, course_id")
    table = CapabilityToken.__table__
    if user_id is not None:
        where = (table.c.subject_id == user_id) & table.c.kind.in_(
            ["student_delegate", "instructor_delegate"]
        )
    elif run_id is not None:
        where = table.c.run_id == run_id
    else:
        where = table.c.course_id == course_id
    result = db.execute(
        update(table).where(where, table.c.revoked_at.is_(None)).values(revoked_at=_now())
    )
    audit.append(
        db,
        actor_kind="system",
        actor_id=actor_id,
        action="revoke_tokens",
        decision="allowed",
        on_behalf_of=user_id or run_id,
        course_id=_context_course(db),
        result_summary={"revoked": result.rowcount},
    )
    return result.rowcount


class TokenMaskFilter(logging.Filter):
    """Mask anything that looks like a capability token or a bearer value in log records."""

    @staticmethod
    def mask(text: str) -> str:
        return _TOKEN_IN_TEXT.sub(MASK, _BEARER.sub(rf"\g<1>{MASK}", text))

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self.mask(record.getMessage())
        record.args = None
        return True
