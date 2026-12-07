"""Server-side sessions and signed browser values (E4; 01-interfaces.md §4.1; C27, C28).

The session cookie is the session ID plus an HMAC made with the session_secret Docker secret,
so someone who can only read the sessions table can't forge a cookie. Times are compared by
PostgreSQL's clock, the one D3's release_session_is_fresh() uses.
"""

import hashlib
import hmac
from dataclasses import dataclass
from datetime import timedelta
from functools import cache
from pathlib import Path
from time import time
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import func, insert, select, update

from backend.db.models import User, UserSession

SECRET_PATH = Path("/run/secrets/session_secret")
IDLE = timedelta(minutes=30)  # §4.1, for instructors and students
MAX_AGE = timedelta(hours=12)  # starting value: sign in again at least once a day
REAUTH = timedelta(minutes=5)  # C28; release_session_is_fresh() enforces the same limit
PENDING_SECONDS = 5 * 60  # time to enter the TOTP code after the password


@cache
def _secret() -> bytes:
    value = SECRET_PATH.read_bytes().strip()
    if not value:
        raise ValueError("empty session secret")
    return value


def sign(purpose: str, value: str) -> str:
    return hmac.new(_secret(), f"{purpose}:{value}".encode(), hashlib.sha256).hexdigest()


def seal(purpose: str, value: str) -> str:
    return f"{value}.{sign(purpose, value)}"


def unseal(purpose: str, sealed: str | None) -> str | None:
    value, dot, signature = (sealed or "").rpartition(".")
    if not dot:
        return None
    good = hmac.compare_digest(sign(purpose, value).encode(), signature.encode())
    return value if good else None


def seal_pending(user_id: UUID) -> str:
    """Proof that this browser passed the password step. Opens nothing except /auth/totp."""
    return seal("pending", f"{user_id}:{int(time()) + PENDING_SECONDS}")


def unseal_pending(sealed: str | None) -> UUID | None:
    value = unseal("pending", sealed)
    if value is None:
        return None
    user_id, _, expires = value.partition(":")
    return UUID(user_id) if time() < int(expires) else None


@dataclass(frozen=True, slots=True)
class CurrentUser:
    id: UUID
    session_id: UUID
    display_name: str
    role: Literal["student", "instructor"]
    reauth_fresh: bool


def create(db, user_id: UUID) -> UUID:
    session_id = uuid4()
    db.execute(insert(UserSession.__table__).inline().values(id=session_id, user_id=user_id))
    return session_id


def touch(db, session_id: UUID) -> CurrentUser | None:
    """Load a live session and restart its idle timer; None if revoked, idle or too old."""
    table = UserSession.__table__
    row = db.execute(
        update(table)
        .where(
            table.c.id == session_id,
            table.c.revoked_at.is_(None),
            table.c.last_seen_at > func.now() - IDLE,
            table.c.created_at > func.now() - MAX_AGE,
        )
        .values(last_seen_at=func.now())
        .returning(
            table.c.user_id,
            func.coalesce(table.c.reauth_at > func.now() - REAUTH, False),
        )
    ).one_or_none()
    if row is None:
        return None
    user_id, fresh = row
    user = db.execute(select(User.display_name, User.role).where(User.id == user_id)).one()
    return CurrentUser(user_id, session_id, user.display_name, user.role, fresh)


def mark_reauthenticated(db, session_id: UUID) -> None:
    table = UserSession.__table__
    db.execute(update(table).where(table.c.id == session_id).values(reauth_at=func.now()))


def revoke(db, session_id: UUID) -> None:
    table = UserSession.__table__
    db.execute(
        update(table)
        .where(table.c.id == session_id, table.c.revoked_at.is_(None))
        .values(revoked_at=func.now())
    )
