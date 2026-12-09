"""TOTP second factor for instructors (E4, C27, C28).

Secrets are encrypted at rest with the totp_encryption_key Docker secret. The user's ID is
encrypted with the secret, so a row copied to another account doesn't decrypt to a usable one.
"""

import hmac
import os
from functools import cache
from pathlib import Path
from threading import Lock
from time import time
from uuid import UUID

import pyotp
from cryptography.fernet import Fernet, InvalidToken

KEY_PATH = Path("/run/secrets/totp_encryption_key")
STEP_SECONDS = 30
DRIFT_STEPS = 1  # accept the previous and next code, for clock drift

_lock = Lock()
_last_step: dict[UUID, int] = {}  # newest time step used per account: a code works once


def demo_skips_second_factor() -> bool:
    """Local demos only: DEMO_SKIP_2FA=1 on the web service turns C27 and C28's code checks
    off. Unset by default, and never set in CI or tests. Each skip is still audited, with
    reason_code "demo_2fa_skipped", so the log shows that no code was checked.
    """
    return os.environ.get("DEMO_SKIP_2FA") == "1"


@cache
def _fernet() -> Fernet:
    return Fernet(KEY_PATH.read_bytes().strip())


def encrypt_secret(user_id: UUID, secret: str) -> bytes:
    return _fernet().encrypt(f"{user_id}:{secret}".encode("ascii"))


def _decrypt_secret(user_id: UUID, stored: bytes) -> str | None:
    try:
        owner, _, secret = _fernet().decrypt(stored).decode("ascii").partition(":")
    except InvalidToken:
        return None
    return secret if owner == str(user_id) else None


def verify_code(
    user_id: UUID, stored: bytes | None, code: str, *, now: float | None = None
) -> bool:
    """Accept a current code once. An account with no TOTP secret never passes."""
    secret = _decrypt_secret(user_id, stored) if stored else None
    if secret is None:
        return False
    otp = pyotp.TOTP(secret, interval=STEP_SECONDS)
    current = int((time() if now is None else now) // STEP_SECONDS)
    with _lock:
        for step in range(current - DRIFT_STEPS, current + DRIFT_STEPS + 1):
            if step > _last_step.get(user_id, -1) and hmac.compare_digest(
                otp.generate_otp(step), code
            ):
                _last_step[user_id] = step
                return True
    return False
