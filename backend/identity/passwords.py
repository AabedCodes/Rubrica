"""Password checks (E4, C27): Argon2id with the library's defaults."""

from threading import BoundedSemaphore

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_HASHER = PasswordHasher()
# Checked when the account doesn't exist, so that answer takes as long as a wrong password.
_DUMMY_HASH = _HASHER.hash("no such account")
# Each check uses 64 MiB; a login flood must not exhaust the web container's memory (T-25).
_SLOTS = BoundedSemaphore(4)


def hash_password(password: str) -> str:
    return _HASHER.hash(password)


def _matches(stored: str, password: str) -> bool:
    with _SLOTS:
        return _HASHER.verify(stored, password)


def verify_password(stored: str | None, password: str) -> bool:
    """False for a wrong password, an unknown account (None) or an unusable stored hash."""
    try:
        return _matches(stored or _DUMMY_HASH, password) and stored is not None
    except InvalidHashError:
        verify_password(None, password)
        return False
    except VerificationError:
        return False
