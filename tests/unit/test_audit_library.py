"""Tests for the audit library and chain verifier (E6, C11; evidence for T-32).

The first group needs no database. The chain tests run on the disposable PostgreSQL
(make test-db-up; RUBRICA_D1_TEST_PORT) and skip without it. Every tamper happens inside
an owner transaction that is rolled back, so tests don't affect each other.
"""

import hashlib
from uuid import uuid4

import pytest

from backend.common import audit

# --- redaction and result_summary (no database) --------------------------------------


def test_e6_strings_over_64_chars_become_length_and_hash():
    short, long = "x" * 64, "y" * 65
    out = audit.redact({"short": short, "long": long})
    assert out["short"] == short
    assert out["long"] == {"len": 65, "sha256": hashlib.sha256(long.encode()).hexdigest()}


def test_e6_redaction_is_recursive_and_converts_ids():
    sid = uuid4()
    text = "Synthetic appeal text CANARY-T32-a1b2 " * 3
    out = audit.redact({"submission_id": sid, "nested": [{"reason_text": text}], "k": 3})
    assert out["submission_id"] == str(sid)
    assert out["k"] == 3
    assert out["nested"][0]["reason_text"]["len"] == len(text)
    assert "CANARY-T32" not in str(out)


@pytest.mark.parametrize(
    "summary",
    [{"note": "The student asked for full marks"}, {"x": object()}, {"ids": ["a b"]}],
)
def test_e6_result_summary_rejects_free_text(summary):
    with pytest.raises(ValueError):
        audit.check_summary(summary)


def test_e6_result_summary_accepts_ids_codes_and_counts():
    gid = uuid4()
    summary = {"proposed_grade_id": gid, "count": 2, "status": "pending", "ok": True}
    assert audit.check_summary(summary)["proposed_grade_id"] == str(gid)


@pytest.mark.parametrize(("actor_kind", "decision"), [("model", "allowed"), ("agent", "maybe")])
def test_e6_append_rejects_bad_enums_before_touching_the_database(actor_kind, decision):
    with pytest.raises(ValueError):
        audit.append(None, actor_kind=actor_kind, actor_id="x", action="a", decision=decision)


# --- the chain, on the disposable database -------------------------------------------


def _write(world, action: str, **kw):
    from backend.db import SessionContext

    with world.as_role("rubrica_fetch", SessionContext("system")) as db:
        return audit.append(
            db, actor_kind="system", actor_id="fetcher", action=action, decision="allowed", **kw
        )


def _verify(world, *tamper_sql: str, **params):
    """Verify as the owner, optionally after tamper statements that are rolled back."""
    from sqlalchemy import text

    with world.owner.connect() as conn:
        try:
            if tamper_sql:
                conn.execute(text("ALTER TABLE audit_log DISABLE TRIGGER audit_log_append_only"))
            for statement in tamper_sql:
                conn.execute(text(statement), params)
            return audit.verify_chain(conn)
        finally:
            conn.rollback()


def test_e6_appended_rows_form_an_intact_chain(rubrica_db):
    from sqlalchemy import text

    first = _write(rubrica_db, "e6-first", args={"reason_text": "z" * 100})
    second = _write(rubrica_db, "e6-second", result_summary={"count": 1})
    query = text("SELECT prev_hash, hash, args_redacted FROM audit_log WHERE id = :id")
    with rubrica_db.owner.connect() as conn:
        one = conn.execute(query, {"id": first}).one()
        two = conn.execute(query, {"id": second}).one()
        head = conn.scalar(text("SELECT hash FROM audit_head"))
    assert one.hash and two.hash and one.hash != two.hash
    assert two.prev_hash == one.hash  # the trigger linked them
    assert head == two.hash
    assert one.args_redacted["reason_text"]["len"] == 100  # free text never stored
    result = _verify(rubrica_db)
    assert result.status == "intact" and result.rows_checked >= 2


def test_e6_audit_row_rolls_back_with_the_action(rubrica_db):
    from backend.db import SessionContext

    before = _verify(rubrica_db).rows_checked
    with (
        pytest.raises(RuntimeError, match="action failed"),
        rubrica_db.as_role("rubrica_fetch", SessionContext("system")) as db,
    ):
        audit.append(db, actor_kind="system", actor_id="fetcher", action="e6-x", decision="denied")
        raise RuntimeError("action failed")
    after = _verify(rubrica_db)
    assert (after.status, after.rows_checked) == ("intact", before)


def test_e6_verifier_ignores_the_session_time_zone(rubrica_db):
    from sqlalchemy import text

    with rubrica_db.owner.connect() as conn:
        conn.execute(text("SET timezone = 'Asia/Kolkata'"))
        assert audit.verify_chain(conn).status == "intact"
        conn.rollback()


def test_t32_verifier_names_a_tampered_row(rubrica_db):
    target = _write(rubrica_db, "e6-tamper-target", result_summary={"score": 2})
    _write(rubrica_db, "e6-after-target")
    result = _verify(
        rubrica_db,
        "UPDATE audit_log SET result_summary = '{\"score\": 10}' WHERE id = :id",
        id=target,
    )
    assert (result.status, result.first_broken_row, result.problem) == (
        "broken",
        str(target),
        "hash_mismatch",
    )


def test_t32_verifier_detects_a_deleted_middle_row(rubrica_db):
    middle = _write(rubrica_db, "e6-middle")
    after = _write(rubrica_db, "e6-after-middle")
    result = _verify(rubrica_db, "DELETE FROM audit_log WHERE id = :id", id=middle)
    assert (result.first_broken_row, result.problem) == (str(after), "prev_hash_mismatch")


def test_t32_verifier_detects_a_deleted_tail(rubrica_db):
    last = _write(rubrica_db, "e6-tail")
    result = _verify(rubrica_db, "DELETE FROM audit_log WHERE id = :id", id=last)
    assert (result.status, result.problem) == ("broken", "head_mismatch")


def test_t32_verifier_does_not_trust_a_tampered_db_hash_function(rubrica_db):
    """Even if the database's own hash function is replaced to agree with a tampered row,
    the Python recomputation still flags the row."""
    target = _write(rubrica_db, "e6-fn-target", result_summary={"score": 1})
    result = _verify(
        rubrica_db,
        """
        CREATE OR REPLACE FUNCTION public.audit_event_hash(prior text, event public.audit_log)
        RETURNS text LANGUAGE sql AS $$ SELECT event.hash $$
        """,
        "UPDATE audit_log SET result_summary = '{\"score\": 9}' WHERE id = :id",
        id=target,
    )
    assert (result.status, result.first_broken_row) == ("broken", str(target))


def test_e6_cli_reports_intact_and_exit_code(rubrica_db, monkeypatch, capsys):
    import verify_audit_chain

    url = rubrica_db.owner.url.render_as_string(hide_password=False)
    monkeypatch.setenv("RUBRICA_AUDIT_DSN", url)
    assert verify_audit_chain.main([]) == 0
    assert "audit chain intact" in capsys.readouterr().out
    monkeypatch.delenv("RUBRICA_AUDIT_DSN")
    assert verify_audit_chain.main([]) == 2
