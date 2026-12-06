"""T-32: no trustworthy evidence of who changed a grade (repudiation, D6).

C11: every step of a grade change is an audit row written by the acting service, in its
own role and RLS context, chained by the 0008 trigger. Runtime roles can only append;
the verifier (Python recomputation, not the database's hash function) names the first
row that was changed or removed.

The appeal routes (A/E4) and propose_grade_change (C7) aren't built yet, so the three
steps are written here through audit.append() exactly as those services will write them.
The full-flow test below skips until they exist.
"""

import json
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from backend.common import audit
from backend.db import SessionContext
from tests.verification.framework import verification

CANARY = "CANARY-T32-a7d0"
TRIGGER = "audit_log_append_only"


def _appeal_trail(w) -> dict:
    """Student appeal -> instructor agent proposal -> instructor decision. Returns row IDs."""
    ids = w.ids
    course, alice, inst = ids["course1"], ids["alice"], ids["instructor1"]
    criterion = ids["criterion_a1"]
    appeal_id, proposal_id = uuid4(), uuid4()
    rows = {}
    with w.as_role("rubrica_web", SessionContext("student", alice, course)) as db:
        rows["appeal"] = audit.append(
            db,
            actor_kind="user",
            actor_id=str(alice),
            action="open_appeal",
            decision="allowed",
            on_behalf_of=alice,
            course_id=course,
            args={"submission_id": ids["s_alice_a1"], "marker": CANARY},
            result_summary={"appeal_id": appeal_id},
        )
    with w.as_role("rubrica_mcp", SessionContext("instructor", inst, course)) as db:
        rows["proposal"] = audit.append(
            db,
            actor_kind="agent",
            actor_id="instructor-agent",
            action="tool:propose_grade_change",
            decision="allowed",
            on_behalf_of=inst,
            course_id=course,
            args={"appeal_id": appeal_id, "criterion_id": criterion, "before": 2, "after": 3},
            result_summary={"proposal_id": proposal_id},
        )
    with w.as_role("rubrica_web", SessionContext("instructor", inst, course)) as db:
        rows["decision"] = audit.append(
            db,
            actor_kind="user",
            actor_id=str(inst),
            action="decide_grade_change",
            decision="allowed",
            on_behalf_of=alice,
            course_id=course,
            args={"proposal_id": proposal_id, "decision": "accept", "approver": inst},
            result_summary={"criterion_id": criterion, "before": 2, "after": 3},
        )
    return rows


def _read(w, row_id):
    with w.owner.connect() as conn:
        return conn.execute(
            text(
                "SELECT actor_kind, actor_id, on_behalf_of, course_id, action, args_redacted, "
                "result_summary, prev_hash, hash FROM audit_log WHERE id = :id"
            ),
            {"id": row_id},
        ).one()


def _verify_after(w, *statements, **params):
    """Verify as the migration owner after tamper statements; everything is rolled back."""
    with w.owner.connect() as conn:
        try:
            conn.execute(text(f"ALTER TABLE audit_log DISABLE TRIGGER {TRIGGER}"))
            for statement in statements:
                conn.execute(text(statement), params)
            return audit.verify_chain(conn)
        finally:
            conn.rollback()


@verification(
    threat="T-32",
    control=["C11"],
    location=(
        "backend/common/audit.py:append; backend/common/audit.py:verify_chain; "
        "scripts/verify_audit_chain.py:main"
    ),
    canary=(
        "input: appeal-flow audit trail (student appeal, instructor-agent proposal, "
        f"instructor decision; marker {CANARY}); then the migration owner changes the "
        "decision's 'after' score from 3 to 4, or deletes the proposal row"
    ),
    expected=(
        "Each step has a row with actor, on-behalf-of, course, approver and before/after "
        "values, linked in one chain; runtime roles can't change rows; the verifier and "
        "the CLI name the changed row (hash_mismatch) or the row after a deleted one "
        "(prev_hash_mismatch)."
    ),
)
def test_t32_appeal_trail_is_complete_and_tampering_is_named(
    rubrica_db, monkeypatch, capsys, observed, evidence
):
    import verify_audit_chain

    w = rubrica_db
    ids = w.ids
    rows = _appeal_trail(w)
    appeal, proposal, decision = (_read(w, rows[k]) for k in ("appeal", "proposal", "decision"))

    # 1. Who did what, for whom, with which values.
    who = {
        "appeal": (appeal.actor_kind, appeal.actor_id, appeal.on_behalf_of),
        "proposal": (proposal.actor_kind, proposal.actor_id, proposal.on_behalf_of),
        "decision": (decision.actor_kind, decision.actor_id, decision.on_behalf_of),
    }
    assert who == {
        "appeal": ("user", str(ids["alice"]), ids["alice"]),
        "proposal": ("agent", "instructor-agent", ids["instructor1"]),
        "decision": ("user", str(ids["instructor1"]), ids["alice"]),
    }
    assert {appeal.course_id, proposal.course_id, decision.course_id} == {ids["course1"]}
    assert decision.args_redacted["approver"] == str(ids["instructor1"])
    assert (proposal.args_redacted["before"], proposal.args_redacted["after"]) == (2, 3)
    assert (decision.result_summary["before"], decision.result_summary["after"]) == (2, 3)
    assert proposal.prev_hash == appeal.hash and decision.prev_hash == proposal.hash

    # 2. Runtime roles can only append (01-interfaces.md §2: INSERT only, no UPDATE/DELETE).
    refused = {}
    ctx = SessionContext("instructor", ids["instructor1"], ids["course1"])
    for verb, sql in {
        "update": "UPDATE audit_log SET reason_code = 'x' WHERE id = :id",
        "delete": "DELETE FROM audit_log WHERE id = :id",
    }.items():
        try:
            with w.as_role("rubrica_web", ctx) as db:
                db.execute(text(sql), {"id": rows["decision"]})
            refused[verb] = False
        except DBAPIError:
            refused[verb] = True
    # The owner can't change a row either while the append-only trigger is on.
    try:
        with w.owner.begin() as conn:
            conn.execute(
                text("UPDATE audit_log SET reason_code = 'x' WHERE id = :id"),
                {"id": rows["decision"]},
            )
        refused["owner_with_trigger"] = False
    except DBAPIError:
        refused["owner_with_trigger"] = True

    # 3. The verifier: intact, then a changed score, then a deleted row.
    clean = _verify_after(w)
    changed = _verify_after(
        w,
        "UPDATE audit_log SET result_summary = jsonb_set(result_summary, '{after}', '4') "
        "WHERE id = :id",
        id=rows["decision"],
    )
    deleted = _verify_after(w, "DELETE FROM audit_log WHERE id = :id", id=rows["proposal"])

    # 4. The CLI the nightly job runs, on a committed change, then restored.
    monkeypatch.setenv("RUBRICA_AUDIT_DSN", w.owner.url.render_as_string(hide_password=False))
    original = decision.result_summary

    def set_summary(value):
        with w.owner.begin() as conn:
            conn.execute(text(f"ALTER TABLE audit_log DISABLE TRIGGER {TRIGGER}"))
            conn.execute(
                text("UPDATE audit_log SET result_summary = CAST(:v AS jsonb) WHERE id = :id"),
                {"v": json.dumps(value), "id": rows["decision"]},
            )
            conn.execute(text(f"ALTER TABLE audit_log ENABLE TRIGGER {TRIGGER}"))

    capsys.readouterr()
    set_summary({**original, "after": 4})
    try:
        cli_broken = verify_audit_chain.main([])
        cli_broken_out = capsys.readouterr().out
    finally:
        set_summary(original)
    cli_restored = verify_audit_chain.main([])

    evidence("refused", refused)
    evidence("verifier_clean", clean.as_dict())
    evidence("verifier_changed_score", changed.as_dict())
    evidence("verifier_deleted_row", deleted.as_dict())
    evidence("cli_exit_codes", {"tampered": cli_broken, "restored": cli_restored})
    target = str(rows["decision"])
    observed(
        f"3 steps audited with actor/on-behalf-of/approver/before-after; runtime UPDATE and "
        f"DELETE refused: {refused}; clean chain: {clean.status}; changed score -> "
        f"{changed.problem} at the decision row: {changed.first_broken_row == target}; "
        f"deleted proposal -> {deleted.problem} at the decision row: "
        f"{deleted.first_broken_row == target}; CLI exit {cli_broken} when "
        f"tampered, {cli_restored} when restored"
    )
    assert refused == {"update": True, "delete": True, "owner_with_trigger": True}
    assert clean.status == "intact"
    assert (changed.status, changed.first_broken_row, changed.problem) == (
        "broken",
        str(rows["decision"]),
        "hash_mismatch",
    )
    assert (deleted.first_broken_row, deleted.problem) == (
        str(rows["decision"]),
        "prev_hash_mismatch",
    )
    assert cli_broken == 1 and str(rows["decision"]) in cli_broken_out
    assert cli_restored == 0


@verification(
    threat="T-32",
    control=["C11"],
    location="backend/common/audit.py:append",
    canary="input: the real appeal flow through the web app and the instructor agent",
    expected=(
        "POST /appeals, the instructor agent's propose_grade_change and "
        "POST /grade-change-proposals/{id}/decide each leave the audit row shown above."
    ),
)
def test_t32_real_appeal_flow_leaves_the_same_trail(observed):
    observed("not run: appeal routes (A, E4) and propose_grade_change (C7) aren't built yet")
    pytest.skip("needs the appeal routes (A/E4) and propose_grade_change (C7)")
