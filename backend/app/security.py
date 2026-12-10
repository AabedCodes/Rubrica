"""CSRF, security headers and the access checks every route uses (E4; C27, C28, C29; TB-1).

Route owners:
- signed in:              user: CurrentUser = Depends(current_user)
- member of {course_id}:  member: Member = Depends(require_course_member)
- instructor of it:       member: Member = Depends(require_course_instructor)
- plus a fresh TOTP code: dependencies=[Depends(require_reauth)]

Open the database with member.context(), so RLS (C31) re-checks the same identity.
CSRF needs nothing per route: the middleware checks every state-changing /api request.
"""

import hmac
import logging
import re
import secrets
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from ipaddress import ip_address
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, Request, Response
from sqlalchemy import select

from backend.app.errors import ApiError, error_response
from backend.common import audit, settings
from backend.db.models import Enrollment
from backend.db.session import SessionContext, session
from backend.identity import sessions
from backend.identity.sessions import CurrentUser
from backend.identity.totp import demo_skips_second_factor

log = logging.getLogger("rubrica.web")

ROLE = "rubrica_web"
SESSION_COOKIE = "rubrica_session"
PENDING_COOKIE = "rubrica_pending"
CSRF_COOKIE = "rubrica_csrf"
_FRAMEABLE = re.compile(r"^/api/materials/[0-9a-fA-F-]{36}/file$")
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


# ---------------------------------------------------------------- cookies and CSRF


def set_cookie(response: Response, name: str, value: str) -> None:
    """A browser-session cookie; the server decides when its contents expire."""
    response.set_cookie(name, value, path="/", httponly=True, secure=True, samesite="strict")


def clear_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, path="/", httponly=True, secure=True, samesite="strict")


def session_id(request: Request) -> UUID | None:
    value = sessions.unseal("session", request.cookies.get(SESSION_COOKIE))
    return UUID(value) if value else None


def new_csrf_nonce() -> str:
    return secrets.token_hex(32)


def csrf_token(request: Request, nonce: str) -> str:
    """Tied to this browser's CSRF cookie and its session, so a token from before sign-in
    stops working after it. The TOTP step has no session yet and keeps the login token."""
    return sessions.sign("csrf", f"{nonce}:{session_id(request) or ''}")


def _csrf_ok(request: Request) -> bool:
    nonce = request.cookies.get(CSRF_COOKIE)
    sent = request.headers.get("X-CSRF-Token", "")
    return bool(nonce) and hmac.compare_digest(csrf_token(request, nonce).encode(), sent.encode())


def _too_large(request: Request) -> bool:
    """C10, T-26: refuse by Content-Length, before anything reads the body. Browsers always
    send it for a body; a chunked request has none and is refused."""
    if request.method in SAFE_METHODS:
        return False
    if "transfer-encoding" in request.headers:
        return True
    upload = request.headers.get("content-type", "").startswith("multipart/form-data")
    allowed = settings.MAX_UPLOAD_BODY_BYTES if upload else settings.MAX_BODY_BYTES
    length = request.headers.get("content-length", "0")
    return not length.isdecimal() or int(length) > allowed


async def security_middleware(request: Request, call_next) -> Response:
    is_api = request.url.path.startswith("/api/")
    try:
        if is_api and request.method not in SAFE_METHODS and not _csrf_ok(request):
            response = error_response("csrf_invalid")
        elif _too_large(request):
            response = error_response("invalid_request")
        else:
            response = await call_next(request)
    except Exception as error:  # noqa: BLE001 (last resort: fixed code, no details)
        # Type and stack only: a database error's message can quote row contents.
        stack = "".join(traceback.format_tb(error.__traceback__, limit=-8))
        log.error("unhandled %s\n%s", type(error).__name__, stack)
        response = error_response("internal")
    for name, value in HEADERS.items():
        response.headers[name] = value
    if _FRAMEABLE.match(request.url.path) and response.status_code == 200:
        # The material viewer embeds this PDF; only our own pages may frame it.
        response.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
    if is_api:
        response.headers["Cache-Control"] = "no-store"
    return response


def client_ip(request: Request) -> str:
    """The browser's address as `edge` saw it (squid replaces X-Forwarded-For with it)."""
    try:
        return str(ip_address(request.headers.get("X-Forwarded-For", "").strip()))
    except ValueError:
        return request.client.host if request.client else "unknown"


# ---------------------------------------------------------------- access checks


def current_user(request: Request) -> CurrentUser:
    wanted = session_id(request)
    if wanted is not None:
        with session(ROLE, SessionContext("system")) as db:
            user = sessions.touch(db, wanted)
        if user is not None:
            return user
    raise ApiError("unauthenticated")


SignedIn = Annotated[CurrentUser, Depends(current_user)]


def require_role(role: Literal["student", "instructor"]) -> Callable[..., CurrentUser]:
    """For routes without a course. Course routes use require_course_*."""

    def check(user: SignedIn) -> CurrentUser:
        if user.role != role:
            raise ApiError("forbidden")
        return user

    return check


@dataclass(frozen=True, slots=True)
class Member:
    user: CurrentUser
    course_id: UUID
    role: Literal["student", "instructor"]

    def context(self) -> SessionContext:
        return SessionContext(self.role, self.user.id, self.course_id)


def course_member(user: CurrentUser, course_id: UUID) -> Member:
    """C29. Routes addressed by a record ID call this with that record's course."""
    with session(ROLE, SessionContext(user.role, user.id, course_id)) as db:
        role = db.scalar(
            select(Enrollment.role).where(
                Enrollment.course_id == course_id, Enrollment.user_id == user.id
            )
        )
    if role is None:
        raise ApiError("not_found")
    if role == "instructor" and user.role != "instructor":
        raise ApiError("forbidden")  # a student account has no TOTP, so no instructor rights (C27)
    return Member(user, course_id, role)


def require_course_member(course_id: UUID, user: SignedIn) -> Member:
    return course_member(user, course_id)


def require_course_instructor(
    member: Annotated[Member, Depends(require_course_member)],
) -> Member:
    if member.role != "instructor":
        raise ApiError("forbidden")
    return member


def require_reauth(user: SignedIn) -> CurrentUser:
    """C28: an instructor who re-entered a TOTP code in the last 5 minutes (sessions.REAUTH)."""
    if user.role != "instructor":
        raise ApiError("forbidden")
    if not user.reauth_fresh:
        if not demo_skips_second_factor():
            raise ApiError("reauth_required")
        # Local demo switch: mark the session as re-authenticated, so the release service's
        # own freshness check (0010) passes too, and record that no code was checked.
        with session(ROLE, SessionContext("system")) as db:
            sessions.mark_reauthenticated(db, user.session_id)
            audit.append(
                db,
                actor_kind="user",
                actor_id=str(user.id),
                action="reauth",
                decision="allowed",
                reason_code="demo_2fa_skipped",
            )
    return user
