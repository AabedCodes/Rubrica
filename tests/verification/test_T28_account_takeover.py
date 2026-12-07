"""T-28: account takeover with a reused or guessed password (C27; TB-1)."""

from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import func, select

from backend.db.models import UserSession
from backend.identity import limits
from tests.verification.framework import verification


@verification(
    threat="T-28",
    control="C27",
    location="backend/app/routes/auth.py:login; backend/identity/limits.py:FixedWindow",
    canary="input: repeated wrong passwords for a real and an unknown account, then the right one",
    expected="The account is locked after 5 failures, even for the right password, and an "
    "unknown account gets the same answers. One address is stopped after 30 failures.",
)
def test_t28_password_guessing_is_locked_out(rubrica_db, api_client_factory, observed, evidence):
    client = api_client_factory(rubrica_db, "alice", sign_in=False)
    known = [client.login("alice", "wrong").error for _ in range(limits.ACCOUNT_FAILURES + 1)]
    unknown = [client.login("nobody", "wrong").error for _ in range(limits.ACCOUNT_FAILURES + 1)]
    right = client.login("alice").error
    evidence("answers_per_attempt", known)
    assert known == ["invalid_credentials"] * limits.ACCOUNT_FAILURES + ["rate_limited"]
    assert unknown == known
    assert right == "rate_limited"

    sprayer = api_client_factory(rubrica_db, "bob", sign_in=False)
    sprayer.ip = "198.51.100.7"
    spray = [sprayer.login(f"user{n}", "wrong").error for n in range(limits.IP_FAILURES + 1)]
    assert spray == ["invalid_credentials"] * limits.IP_FAILURES + ["rate_limited"]
    sprayer.ip = "198.51.100.8"
    assert sprayer.login("bob").status == 200  # other addresses and accounts keep working
    observed(
        f"Locked after {limits.ACCOUNT_FAILURES} failures (right password also refused); same "
        f"answers for an unknown account; one address stopped after {limits.IP_FAILURES}."
    )


@verification(
    threat="T-28",
    control=["C27", "C28"],
    location="backend/app/routes/auth.py:totp; backend/identity/totp.py:verify_code",
    canary="input: an instructor's correct password with no TOTP code, then wrong and reused codes",
    expected="The password alone opens no session and no instructor endpoint. Codes are limited "
    "to 5 failures and work once.",
)
def test_t28_instructor_password_alone_is_not_enough(
    rubrica_db, api_client_factory, observed, evidence
):
    world = rubrica_db
    thief = api_client_factory(world, "instructor1", sign_in=False)
    assert thief.login("instructor1").json == {"status": "totp_required"}
    blocked = [thief.get(p).error for p in ("/me", "/courses", f"/courses/{world.ids['course1']}")]
    count = select(func.count()).where(UserSession.user_id == world.ids["instructor1"])
    with world.owner.connect() as conn:
        rows = conn.scalar(count)
    evidence("instructor_sessions", rows)
    assert blocked == ["unauthenticated"] * 3
    assert rows == 0

    right = thief.code()
    wrong = f"{(int(right) + 1) % 1_000_000:06d}"
    guesses = [thief.post("/auth/totp", {"code": wrong}).error for _ in range(6)]
    assert guesses == ["totp_invalid"] * limits.ACCOUNT_FAILURES + ["rate_limited"]
    assert thief.post("/auth/totp", {"code": right}).error == "rate_limited"

    owner = api_client_factory(world, "instructor1", sign_in=False)
    owner.login("instructor1")
    code = owner.code()
    assert owner.post("/auth/totp", {"code": code}).status == 204
    assert owner.post("/auth/reauth", {"code": code}).error == "totp_invalid"  # used already
    observed(
        "Correct password without TOTP: 0 sessions, instructor endpoints refused; "
        "5 wrong codes lock the second factor; a used code is refused."
    )


def test_t28_parallel_guesses_share_one_limit():
    window = limits.FixedWindow(limits.ACCOUNT_FAILURES)
    with ThreadPoolExecutor(16) as pool:
        used = list(pool.map(lambda _: window.take("alice"), range(200)))
    assert sum(n <= window.limit for n in used) == limits.ACCOUNT_FAILURES
