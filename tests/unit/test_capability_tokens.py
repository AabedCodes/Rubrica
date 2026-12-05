"""Tests for capability tokens (E5; C21, C32, C30; feeds B5's token-scope suite).

Most tests run on the disposable PostgreSQL (make test-db-up; RUBRICA_D1_TEST_PORT) and
skip without it. The pepper is a fake CANARY-T19 value, never the real Docker secret.
"""

import logging
from datetime import UTC, datetime, timedelta

import pytest

from backend.identity import tokens

FAKE_PEPPER = b"CANARY-T19-e5a7"


@pytest.fixture(autouse=True)
def fake_pepper(monkeypatch):
    monkeypatch.setattr(tokens, "_pepper", lambda: FAKE_PEPPER)


# --- no database -----------------------------------------------------------------------


def test_c32_scope_table_matches_01_interfaces_section_5():
    assert tokens.SCOPES["student_delegate"] == {
        "search_course_material",
        "get_my_feedback",
        "open_appeal",
    }
    assert "store_proposed_grade" not in tokens.SCOPES["student_delegate"]
    assert "list_appeals" not in tokens.SCOPES["student_delegate"]
    assert tokens.SCOPES["grading_run"] == {
        "list_run_submissions",
        "store_proposed_grade",
        "send_to_manual_queue",
    }


@pytest.mark.parametrize(
    ("kind", "kw"),
    [
        ("student_delegate", {"scopes": {"store_proposed_grade"}}),  # B5: never mintable
        ("student_delegate", {"scopes": {"open_appeal", "list_appeals"}}),
        ("student_delegate", {"ttl": timedelta(minutes=11)}),
        ("student_delegate", {"run_id": "x"}),
        ("grading_run", {"ttl": None}),
        ("grading_run", {"ttl": timedelta(hours=5)}),
        ("admin", {}),
    ],
)
def test_c32_mint_refuses_out_of_policy_requests_before_writing(kind, kw):
    base = {"course_id": "c", "subject_id": "u"}
    if kind == "grading_run":
        base = {"course_id": "c", "run_id": "r", "assignment_id": "a"}
    with pytest.raises(ValueError):
        tokens.mint(None, kind, **{**base, **kw})  # db=None: must fail before any write


@pytest.mark.parametrize("bad", [None, "", "short", "x" * 43 + "!", "a" * 44])
def test_c32_verify_rejects_malformed_tokens_without_a_lookup(bad):
    assert tokens.verify(bad, audience="mcp-server") is None


def test_c32_verify_rejects_other_audiences_without_a_lookup():
    assert tokens.verify("a" * 43, audience="web") is None


def test_c32_log_filter_masks_tokens_and_bearer_values():
    raw = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abcde"
    assert len(raw) == 43
    record = logging.LogRecord(
        "t", logging.INFO, __file__, 1, "got %s and Bearer xyz", (raw,), None
    )
    tokens.TokenMaskFilter().filter(record)
    assert raw not in record.getMessage()
    assert record.getMessage() == "got [token] and Bearer [token]"


def test_c32_log_filter_keeps_uuids_and_hashes():
    text = "run 3f6c2a1e-8c4b-4f1e-9a2d-1b2c3d4e5f60 hash " + "a" * 64
    assert tokens.TokenMaskFilter.mask(text) == text


# --- on the disposable database --------------------------------------------------------


def _mint(world, kind="student_delegate", **kw):
    from backend.db import SessionContext

    ids = world.ids
    if kind == "grading_run":
        defaults = {
            "course_id": ids["course1"],
            "run_id": ids["run1"],
            "assignment_id": ids["a1"],
            "ttl": timedelta(minutes=30),
        }
    else:
        subject = ids["alice"] if kind == "student_delegate" else ids["instructor1"]
        defaults = {"course_id": ids["course1"], "subject_id": subject}
    args = {**defaults, **kw}
    with world.as_role("rubrica_web", SessionContext("system", course_id=args["course_id"])) as db:
        return tokens.mint(db, kind, **args)


@pytest.fixture
def as_mcp(monkeypatch):
    """verify() as the MCP server would call it: as rubrica_mcp (as_role switches DB_ROLE)."""

    def verify(raw, **kw):
        monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
        return tokens.verify(raw, audience="mcp-server", **kw)

    return verify


@pytest.mark.parametrize("kind", ["student_delegate", "instructor_delegate", "grading_run"])
def test_c32_minted_token_verifies_with_its_own_context(rubrica_db, as_mcp, kind):
    raw = _mint(rubrica_db, kind)
    ctx = as_mcp(raw)
    assert ctx is not None
    assert ctx.kind == kind and ctx.course_id == rubrica_db.ids["course1"]
    assert ctx.scopes == tokens.SCOPES[kind]
    if kind == "grading_run":
        assert (ctx.run_id, ctx.subject_id) == (rubrica_db.ids["run1"], None)
        assert ctx.session_context().actor_kind == "grading_run"


def test_c32_only_the_hmac_is_stored_and_the_mint_is_audited(rubrica_db, as_mcp):
    from sqlalchemy import text

    raw = _mint(rubrica_db)
    with rubrica_db.owner.connect() as conn:
        stored = conn.execute(
            text("SELECT token_hash FROM capability_tokens WHERE token_hash = :h"),
            {"h": tokens.token_hash(raw)},
        ).scalar_one()
        leaked = conn.scalar(
            text("SELECT count(*) FROM capability_tokens WHERE token_hash LIKE '%' || :r || '%'"),
            {"r": raw},
        )
        audit_text = conn.scalar(
            text("SELECT string_agg(a::text, ' ') FROM audit_log a WHERE action = 'mint_token'")
        )
    assert stored != raw and len(stored) == 64 and leaked == 0
    assert audit_text and raw not in audit_text  # the mint is audited, the token is not


def test_c32_expired_token_is_refused(rubrica_db, as_mcp):
    raw = _mint(rubrica_db)
    later = datetime.now(UTC) + tokens.DELEGATE_TTL + timedelta(seconds=1)
    assert as_mcp(raw, now=later) is None


def test_c32_unknown_token_is_refused(rubrica_db, as_mcp):
    assert as_mcp("Z" * 43) is None


def test_c32_logout_revokes_all_delegate_tokens_of_that_user(rubrica_db, as_mcp):
    from backend.db import SessionContext

    first, second = _mint(rubrica_db), _mint(rubrica_db)
    other = _mint(rubrica_db, subject_id=rubrica_db.ids["bob"])
    with rubrica_db.as_role("rubrica_web", SessionContext("system")) as db:
        assert tokens.revoke_for(db, user_id=rubrica_db.ids["alice"]) >= 2
    assert as_mcp(first) is None
    assert as_mcp(second) is None
    assert as_mcp(other) is not None  # bob unaffected


def test_c32_run_end_revokes_the_run_token_from_the_grading_role(rubrica_db, as_mcp):
    from backend.db import SessionContext

    raw = _mint(rubrica_db, "grading_run")
    ids = rubrica_db.ids
    ctx = SessionContext("grading_run", course_id=ids["course1"], run_id=ids["run1"])
    with rubrica_db.as_role("rubrica_grading", ctx) as db:
        assert tokens.revoke_for(db, run_id=ids["run1"], actor_id="grading-agent") >= 1
    assert as_mcp(raw) is None


@pytest.mark.parametrize("scope", ["course", "global"])
def test_c30_paused_course_or_kill_switch_refuses_tokens(rubrica_db, as_mcp, scope):
    from sqlalchemy import text

    raw = _mint(rubrica_db)
    where = "course_id = :c" if scope == "course" else "course_id IS NULL"
    with rubrica_db.owner.begin() as conn:
        conn.execute(
            text(f"UPDATE course_controls SET agents_paused = true WHERE {where}"),
            {"c": rubrica_db.ids["course1"]},
        )
    try:
        assert as_mcp(raw) is None
    finally:
        with rubrica_db.owner.begin() as conn:
            conn.execute(text("UPDATE course_controls SET agents_paused = false"))
    assert as_mcp(raw) is not None


def test_c32_token_for_a_course_the_subject_left_is_refused(rubrica_db, as_mcp):
    """Fail closed: if the subject is no longer enrolled, the pause row is invisible."""
    raw = _mint(rubrica_db, subject_id=rubrica_db.ids["carol"])  # carol is in course 2 only
    assert as_mcp(raw) is None


def test_c32_mint_refuses_a_transaction_for_another_course(rubrica_db):
    from backend.db import SessionContext

    ids = rubrica_db.ids
    with (
        pytest.raises(ValueError, match="RLS course"),
        rubrica_db.as_role("rubrica_web", SessionContext("system", course_id=ids["course2"])) as db,
    ):
        tokens.mint(db, "student_delegate", course_id=ids["course1"], subject_id=ids["alice"])
