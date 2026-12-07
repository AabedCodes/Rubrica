"""E4 identity parts without a database (C27, C28, T-28)."""

from uuid import uuid4

import pyotp
import pytest
from cryptography.fernet import Fernet

from backend.identity import passwords, sessions, totp
from backend.identity.limits import FixedWindow


@pytest.fixture(autouse=True)
def fake_secrets(monkeypatch):
    key = Fernet(Fernet.generate_key())
    monkeypatch.setattr(totp, "_fernet", lambda: key)
    monkeypatch.setattr(sessions, "_secret", lambda: b"CANARY-T19-e4c3")
    totp._last_step.clear()


def test_c27_password_hash_is_argon2id_and_unusable_hashes_never_match():
    stored = passwords.hash_password("CANARY-T19-e4c4")
    assert stored.startswith("$argon2id$")
    assert passwords.verify_password(stored, "CANARY-T19-e4c4")
    assert not passwords.verify_password(stored, "wrong")
    assert not passwords.verify_password("!", "!")
    assert not passwords.verify_password(None, "no such account")  # the dummy hash's own text


def test_c27_totp_code_works_once_and_only_near_its_time():
    user, secret = uuid4(), pyotp.random_base32()
    stored, now = totp.encrypt_secret(user, secret), 1_800_000_000
    code = pyotp.TOTP(secret).at(now)
    assert not totp.verify_code(user, stored, code, now=now + 90)
    assert totp.verify_code(user, stored, code, now=now + 30)  # one step of clock drift
    assert not totp.verify_code(user, stored, code, now=now + 30)  # replay
    assert totp.verify_code(user, stored, pyotp.TOTP(secret).at(now + 30), now=now + 30)


def test_c27_totp_secret_is_encrypted_and_bound_to_its_account():
    user, secret = uuid4(), pyotp.random_base32()
    stored = totp.encrypt_secret(user, secret)
    assert secret.encode() not in stored
    code = pyotp.TOTP(secret).now()
    assert not totp.verify_code(uuid4(), stored, code)
    assert not totp.verify_code(user, None, code)
    assert not totp.verify_code(user, b"garbage", code)


def test_signed_values_reject_changes_and_other_purposes(monkeypatch):
    sealed = sessions.seal("session", "abc")
    assert sessions.unseal("session", sealed) == "abc"
    for bad in (None, "", "abc", "abc.", "abd" + sealed[3:], sealed[:-1] + "é"):
        assert sessions.unseal("session", bad) is None
    assert sessions.unseal("pending", sealed) is None

    user = uuid4()
    pending = sessions.seal_pending(user)
    assert sessions.unseal_pending(pending) == user
    later = sessions.time() + sessions.PENDING_SECONDS + 1
    monkeypatch.setattr(sessions, "time", lambda: later)
    assert sessions.unseal_pending(pending) is None


def test_t28_fixed_window_counts_per_key_and_expires():
    clock = [0.0]
    window = FixedWindow(2, seconds=10, clock=lambda: clock[0])
    assert [window.take("a") for _ in range(3)] == [1, 2, 3]
    assert window.take("b") == 1
    window.give_back("b")
    assert window.take("b") == 1
    clock[0] = 10
    assert window.take("a") == 1
    assert set(window._windows) == {"a"}  # expired windows are dropped
