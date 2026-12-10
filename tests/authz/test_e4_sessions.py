"""E4 web app against the real database: sessions, CSRF, re-auth, courses (C27–C29, TB-1)."""

from datetime import timedelta
from typing import Annotated

import pytest
from fastapi import APIRouter, Depends
from sqlalchemy import func, insert, select, text, update

from backend.app import main, security
from backend.db.models import AuditEvent, CapabilityToken, Enrollment, User, UserSession
from backend.db.session import SessionContext
from backend.identity import setup_totp, tokens
from tests.support.api_clients import PASSWORD, make_client

SESSIONS = UserSession.__table__


def _age(world, user: str, **columns) -> None:
    with world.owner.begin() as conn:
        conn.execute(
            update(SESSIONS)
            .where(SESSIONS.c.user_id == world.ids[user], SESSIONS.c.revoked_at.is_(None))
            .values({k: func.now() - v for k, v in columns.items()})
        )


def test_student_signs_in_and_out(rubrica_db):
    client = make_client(rubrica_db, "alice", sign_in=False)
    assert client.get("/me").error == "unauthenticated"
    reply = client.login("alice")
    assert reply.json == {"status": "ok"}
    cookie = reply.set_cookies["rubrica_session"].lower()
    assert all(flag in cookie for flag in ("httponly", "secure", "samesite=strict", "path=/"))
    assert client.get("/me").json == {
        "id": str(rubrica_db.ids["alice"]),
        "display_name": "alice",
        "role": "student",
    }
    stolen = dict(client.cookies)
    assert client.post("/auth/logout").status == 204
    client.cookies = stolen
    assert client.get("/me").error == "unauthenticated"  # revoked on the server


def test_c32_logout_revokes_the_users_agent_tokens(rubrica_db, monkeypatch):
    world = rubrica_db
    monkeypatch.setattr(tokens, "_pepper", lambda: b"CANARY-T19-e4d5")
    client = make_client(world, "alice")
    with world.as_role(
        "rubrica_web", SessionContext("system", course_id=world.ids["course1"])
    ) as db:
        tokens.mint(
            db, "student_delegate", course_id=world.ids["course1"], subject_id=world.ids["alice"]
        )
    client.post("/auth/logout")
    live = select(func.count()).where(
        CapabilityToken.subject_id == world.ids["alice"], CapabilityToken.revoked_at.is_(None)
    )
    with world.owner.connect() as conn:
        assert conn.scalar(live) == 0


@pytest.mark.parametrize(
    "age",
    [{"last_seen_at": timedelta(minutes=31)}, {"created_at": timedelta(hours=13)}],
    ids=["idle", "too_old"],
)
@pytest.mark.parametrize("user", ["alice", "instructor1"])
def test_c27_sessions_expire(rubrica_db, user, age):
    client = make_client(rubrica_db, user)
    assert client.get("/me").status == 200
    _age(rubrica_db, user, **age)
    assert client.get("/me").error == "unauthenticated"


def test_forged_session_cookie_is_refused(rubrica_db):
    """Knowing a session's ID (a leaked sessions table) isn't enough to use it."""
    client = make_client(rubrica_db, "alice")
    session_id, _, signature = client.cookies["rubrica_session"].rpartition(".")
    for forged in (session_id, f"{session_id}.", f"{session_id}.{signature[::-1]}"):
        client.cookies["rubrica_session"] = forged
        assert client.get("/me").error == "unauthenticated"


def test_every_sign_in_gets_a_new_session_and_ends_the_old_one(rubrica_db):
    client = make_client(rubrica_db, "alice")
    old = dict(client.cookies)
    client.login("alice")
    assert client.cookies["rubrica_session"] != old["rubrica_session"]
    client.cookies = old
    assert client.get("/me").error == "unauthenticated"


def test_csrf_token_is_required_and_tied_to_the_session(rubrica_db):
    client = make_client(rubrica_db, "alice", sign_in=False)
    before = client.get("/auth/csrf").json["csrf_token"]
    assert client.login("alice", csrf="").error == "csrf_invalid"
    assert client.login("alice", csrf="0" * 64).error == "csrf_invalid"
    assert client.login("alice", csrf=before).status == 200
    assert client.post("/auth/logout", csrf=before).error == "csrf_invalid"
    other = make_client(rubrica_db, "bob").get("/auth/csrf").json["csrf_token"]
    assert client.post("/auth/logout", csrf=other).error == "csrf_invalid"
    assert client.post("/auth/logout").status == 204


def test_login_token_still_works_for_the_totp_step(rubrica_db):
    """The React client keeps one CSRF token from /auth/login to /auth/totp."""
    client = make_client(rubrica_db, "instructor1", sign_in=False)
    token = client.get("/auth/csrf").json["csrf_token"]
    assert client.login("instructor1", csrf=token).json == {"status": "totp_required"}
    assert client.post("/auth/totp", {"code": client.code()}, csrf=token).status == 204
    assert client.get("/me").json["role"] == "instructor"


def test_c28_reauth_is_needed_and_lasts_five_minutes(rubrica_db, monkeypatch):
    router = APIRouter()

    @router.post("/probe", dependencies=[Depends(security.require_reauth)])
    def probe() -> dict[str, bool]:
        return {"done": True}

    monkeypatch.setattr(main, "ROUTERS", (*main.ROUTERS, router))
    student = make_client(rubrica_db, "alice")
    assert student.post("/probe").error == "forbidden"
    assert student.post("/auth/reauth", {"code": "000000"}).error == "forbidden"

    client = make_client(rubrica_db, "instructor1")
    assert client.post("/probe").error == "reauth_required"  # signing in is not enough
    assert client.reauth().status == 204
    assert client.post("/probe").json == {"done": True}

    # D3's release service reaches the same answer from the same session row.
    session_id = client.cookies["rubrica_session"].partition(".")[0]
    ctx = SessionContext("instructor", rubrica_db.ids["instructor1"], rubrica_db.ids["course1"])
    fresh = text("SELECT public.release_session_is_fresh(:id)")
    with rubrica_db.as_role("rubrica_release", ctx) as db:
        assert db.scalar(fresh, {"id": session_id}) is True
    _age(rubrica_db, "instructor1", reauth_at=timedelta(minutes=6))
    assert client.post("/probe").error == "reauth_required"
    with rubrica_db.as_role("rubrica_release", ctx) as db:
        assert db.scalar(fresh, {"id": session_id}) is False


def test_demo_switch_skips_codes_only_when_set_and_audits_each_skip(rubrica_db, monkeypatch):
    """DEMO_SKIP_2FA=1 (local demos): no TOTP step and no re-auth prompt, but every skip is
    an audit row with reason_code demo_2fa_skipped, and the release service agrees (C28)."""
    router = APIRouter()

    @router.post("/probe", dependencies=[Depends(security.require_reauth)])
    def probe() -> dict[str, bool]:
        return {"done": True}

    monkeypatch.setattr(main, "ROUTERS", (*main.ROUTERS, router))
    monkeypatch.setenv("DEMO_SKIP_2FA", "0")  # anything but "1" leaves C27 and C28 on
    client = make_client(rubrica_db, "instructor1", sign_in=False)
    assert client.login("instructor1").json == {"status": "totp_required"}

    monkeypatch.setenv("DEMO_SKIP_2FA", "1")
    client = make_client(rubrica_db, "instructor1", sign_in=False)
    assert client.login("instructor1").json == {"status": "ok"}
    assert client.get("/me").json["role"] == "instructor"
    assert client.post("/probe").json == {"done": True}
    session_id = client.cookies["rubrica_session"].partition(".")[0]
    ctx = SessionContext("instructor", rubrica_db.ids["instructor1"], rubrica_db.ids["course1"])
    with rubrica_db.as_role("rubrica_release", ctx) as db:
        assert db.scalar(text("SELECT public.release_session_is_fresh(:id)"), {"id": session_id})
    with rubrica_db.owner.connect() as conn:
        skipped = conn.execute(
            select(AuditEvent.action).where(AuditEvent.reason_code == "demo_2fa_skipped")
        ).scalars()
        assert sorted(skipped) == ["login_totp", "reauth"]


def test_c29_courses_are_limited_to_enrolments(rubrica_db):
    ids = rubrica_db.ids
    client = make_client(rubrica_db, "alice")
    course1 = {"id": str(ids["course1"]), "code": "SEC101", "title": "Course 1", "role": "student"}
    assert client.get("/courses").json == [course1]
    assert client.get(f"/courses/{ids['course1']}").json == course1
    assert client.get(f"/courses/{ids['course2']}").error == "not_found"
    assert client.get("/courses/not-a-uuid").error == "invalid_request"


def test_c27_student_account_gets_no_instructor_rights(rubrica_db, monkeypatch):
    """An instructor enrolment on a student account would skip TOTP."""
    ids = rubrica_db.ids
    router = APIRouter()

    @router.get("/probe/{course_id}")
    def probe(
        member: Annotated[security.Member, Depends(security.require_course_instructor)],
    ) -> str:
        return member.role

    monkeypatch.setattr(main, "ROUTERS", (*main.ROUTERS, router))
    with rubrica_db.owner.begin() as conn:
        conn.execute(
            insert(Enrollment).values(
                course_id=ids["course2"], user_id=ids["bob"], role="instructor"
            )
        )
    bob = make_client(rubrica_db, "bob")
    assert bob.get(f"/probe/{ids['course1']}").error == "forbidden"
    assert bob.get(f"/probe/{ids['course2']}").error == "forbidden"
    assert make_client(rubrica_db, "instructor1").get(f"/probe/{ids['course1']}").json == (
        "instructor"
    )


def test_errors_use_fixed_codes_and_every_reply_has_security_headers(
    rubrica_db, monkeypatch, caplog
):
    router = APIRouter()

    @router.get("/crash")
    def crash() -> None:
        raise RuntimeError(f"CANARY-T19-{0xE4E6:x}")  # built here: the stack quotes source lines

    monkeypatch.setattr(main, "ROUTERS", (*main.ROUTERS, router))
    client = make_client(rubrica_db)
    echo = {"email": "a@example.edu", "password": "x", "extra": "CANARY-T28-91ce"}
    replies = {
        "ok": client.get("/healthz", raw=True),
        "not_found": client.get("/nope"),
        "unauthenticated": client.get("/me"),
        "invalid_request": client.post("/auth/login", echo),
        "csrf_invalid": client.post("/auth/login", echo, csrf=""),
        "internal": client.get("/crash"),
    }
    for code, reply in replies.items():
        if code != "ok":
            assert reply.json == {"error": code}
        for name, value in security.HEADERS.items():
            assert reply.header(name) == value
    assert "RuntimeError" in caplog.text
    assert "CANARY-T19-e4e6" not in caplog.text
    assert client.post("/auth/csrf").error == "not_found"  # wrong method
    assert client.post("/auth/login", {"email": "a\x00b", "password": "x"}).status == 400


def test_react_app_is_served_without_hiding_api_404s(rubrica_db, tmp_path):
    (tmp_path / "index.html").write_text("<title>Rubrica</title>", encoding="utf-8")
    client = make_client(rubrica_db, app=main.create_app(tmp_path))
    for path in ("/", "/courses/1/review"):
        assert b"Rubrica" in client.get(path, raw=True).body
    assert client.get("/assets/missing.js", raw=True).error == "not_found"
    assert client.get("/nope").error == "not_found"


def test_c27_make_totp_sets_up_only_instructors_without_a_secret(rubrica_db):
    client = make_client(rubrica_db, "instructor1", sign_in=False)
    with rubrica_db.owner.begin() as conn:
        conn.execute(update(User).where(User.email.like("instr%")).values(totp_secret_enc=None))
        created = setup_totp.setup(conn)
        assert set(created) == {"instructor1@example.edu", "instructor2@example.edu"}
        assert setup_totp.setup(conn) == {}
        assert setup_totp.setup(conn, "alice@example.edu") == {}
    client.totp_secret = created["instructor1@example.edu"]
    client.login("instructor1")
    assert client.post("/auth/totp", {"code": client.code()}).status == 204


def test_audit_rows_hold_no_typed_email_password_or_code(rubrica_db):
    client = make_client(rubrica_db, "alice", sign_in=False)
    client.login("nobody-e4")
    client.login("alice", "wrong-e4")
    client.login("alice")
    with rubrica_db.owner.connect() as conn:
        rows = conn.execute(select(AuditEvent.__table__)).mappings().all()
    dump = " ".join(str(dict(row)) for row in rows)
    assert {"login", "login_totp", "reauth", "logout"} <= {row["action"] for row in rows}
    assert not any(typed in dump for typed in ("nobody-e4", "wrong-e4", PASSWORD, "@example.edu"))
