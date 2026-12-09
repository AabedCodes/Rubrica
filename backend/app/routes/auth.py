"""Sign-in, TOTP, re-authentication and sign-out (E4; 01-interfaces.md §10.2; C27, C28, T-28)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from backend.app.errors import ApiError
from backend.app.security import (
    CSRF_COOKIE,
    PENDING_COOKIE,
    ROLE,
    SESSION_COOKIE,
    SignedIn,
    clear_cookie,
    client_ip,
    csrf_token,
    new_csrf_nonce,
    session_id,
    set_cookie,
)
from backend.common import audit
from backend.db.models import User
from backend.db.session import SessionContext, session
from backend.identity import limits, sessions, tokens
from backend.identity.limits import FixedWindow
from backend.identity.passwords import verify_password
from backend.identity.totp import demo_skips_second_factor, verify_code

router = APIRouter()
SYSTEM = SessionContext("system")


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(_Body):
    email: Annotated[str, Field(min_length=1, max_length=254, pattern=r"^[^\x00-\x1f]+$")]
    password: Annotated[str, Field(min_length=1, max_length=1024)]


class Code(_Body):
    code: Annotated[str, Field(pattern=r"^[0-9]{6}$")]


def _audit(db, action: str, user_id: UUID | None, reason: str | None = None) -> None:
    """Never records the typed email, password or code."""
    audit.append(
        db,
        actor_kind="user" if user_id else "system",
        actor_id=str(user_id) if user_id else "anonymous",
        action=action,
        decision="denied" if reason else "allowed",
        reason_code=reason,
    )


def _deny(action: str, user_id: UUID | None, reason: str) -> ApiError:
    with session(ROLE, SYSTEM) as db:
        _audit(db, action, user_id, reason)
    return ApiError(reason)


def _take(
    action: str, account: FixedWindow, key: str, ip: str, user_id: UUID | None = None
) -> None:
    """Count this attempt against the account and the address, or refuse it."""
    for window, name in ((limits.by_ip, ip), (account, key)):
        used = window.take(name)
        if used == window.limit + 1:  # audit the lock once, not every refused try
            raise _deny(action, user_id, "rate_limited")
        if used > window.limit:
            raise ApiError("rate_limited")


def _sign_in(db, response: Response, user_id: UUID, old_session: UUID | None) -> None:
    """A new session ID every time (no fixation); the browser's old session ends."""
    if old_session is not None:
        sessions.revoke(db, old_session)
    new = sessions.create(db, user_id)
    set_cookie(response, SESSION_COOKIE, sessions.seal("session", str(new)))


@router.get("/auth/csrf")
def csrf(request: Request, response: Response) -> dict[str, str]:
    nonce = request.cookies.get(CSRF_COOKIE)
    if not nonce:
        nonce = new_csrf_nonce()
        set_cookie(response, CSRF_COOKIE, nonce)
    return {"csrf_token": csrf_token(request, nonce)}


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response) -> dict[str, str]:
    email, ip = body.email.strip().lower(), client_ip(request)
    _take("login", limits.passwords_by_account, email, ip)
    with session(ROLE, SYSTEM) as db:
        user = db.execute(
            select(User.id, User.role, User.password_hash).where(User.email == email)
        ).one_or_none()
    if not verify_password(user.password_hash if user else None, body.password):
        raise _deny("login", user.id if user else None, "invalid_credentials")
    limits.passwords_by_account.clear(email)
    limits.by_ip.give_back(ip)
    skipped = user.role == "instructor" and demo_skips_second_factor()
    if user.role == "instructor" and not skipped:  # C27: no session until /auth/totp
        set_cookie(response, PENDING_COOKIE, sessions.seal_pending(user.id))
        return {"status": "totp_required"}
    with session(ROLE, SYSTEM) as db:
        _sign_in(db, response, user.id, session_id(request))
        if skipped:  # local demo switch: recorded as a skip, not a passed check
            audit.append(
                db,
                actor_kind="user",
                actor_id=str(user.id),
                action="login_totp",
                decision="allowed",
                reason_code="demo_2fa_skipped",
            )
        else:
            _audit(db, "login", user.id)
    return {"status": "ok"}


def _check_code(action: str, user_id: UUID, code: str, request: Request) -> None:
    ip = client_ip(request)
    _take(action, limits.codes_by_account, str(user_id), ip, user_id)
    with session(ROLE, SYSTEM) as db:
        stored = db.scalar(
            select(User.totp_secret_enc).where(User.id == user_id, User.role == "instructor")
        )
    if not verify_code(user_id, stored, code):
        raise _deny(action, user_id, "totp_invalid")
    limits.codes_by_account.clear(str(user_id))
    limits.by_ip.give_back(ip)


@router.post("/auth/totp", status_code=204)
def totp(body: Code, request: Request, response: Response) -> None:
    user_id = sessions.unseal_pending(request.cookies.get(PENDING_COOKIE))
    if user_id is None:
        raise ApiError("unauthenticated")
    _check_code("login_totp", user_id, body.code, request)
    clear_cookie(response, PENDING_COOKIE)
    with session(ROLE, SYSTEM) as db:
        _sign_in(db, response, user_id, session_id(request))
        _audit(db, "login_totp", user_id)


@router.post("/auth/reauth", status_code=204)
def reauth(body: Code, request: Request, user: SignedIn) -> None:
    if user.role != "instructor":
        raise ApiError("forbidden")
    _check_code("reauth", user.id, body.code, request)
    with session(ROLE, SYSTEM) as db:
        sessions.mark_reauthenticated(db, user.session_id)
        _audit(db, "reauth", user.id)


@router.post("/auth/logout", status_code=204)
def logout(response: Response, user: SignedIn) -> None:
    with session(ROLE, SYSTEM) as db:
        sessions.revoke(db, user.session_id)
        tokens.revoke_for(db, user_id=user.id)  # C32: the user's agents stop too
        _audit(db, "logout", user.id)
    clear_cookie(response, SESSION_COOKIE)


@router.get("/me")
def me(user: SignedIn) -> dict[str, str]:
    return {"id": str(user.id), "display_name": user.display_name, "role": user.role}
