"""Token-scope suite (B5; C32, C30, C21, C33; TB-8, process 6).

Every test drives the real MCP server over HTTP (CapabilityAuth -> wrapper -> RLS) with
tokens minted by E5's real mint(), as the web app or grading harness would. Refusals at
the HTTP layer are 401 {"error": "E_AUTH"}; refusals inside a tool call are
{"error": "<code>"} in the CallToolResult (01-interfaces.md §5).

Synthetic data only. The pepper is a fake CANARY-T19 value.
"""

import logging
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend.db import SessionContext
from backend.identity import tokens
from backend.mcp_server import tools
from tests.support import mcp as support
from tests.support.grading import gradable_assignment

MCP_ROLE = "rubrica_mcp"
KINDS = ("student_delegate", "instructor_delegate", "grading_run")
ALL_TOOLS = sorted(frozenset().union(*tokens.SCOPES.values()))


@pytest.fixture(autouse=True)
def fake_pepper(monkeypatch):
    monkeypatch.setattr(tokens, "_pepper", lambda: b"CANARY-T19-b5c1")


@pytest.fixture
def mcp(rubrica_db, monkeypatch):
    monkeypatch.setenv("DB_ROLE", MCP_ROLE)
    with support.mcp_http() as client:
        yield client


def _as(world, role, ctx):
    """Run one transaction as another role, then hand DB_ROLE back to the MCP server."""

    class _Ctx:
        def __enter__(self):
            self._cm = world.as_role(role, ctx)
            return self._cm.__enter__()

        def __exit__(self, *exc):
            try:
                return self._cm.__exit__(*exc)
            finally:
                world._patch.setenv("DB_ROLE", MCP_ROLE)

    return _Ctx()


def _mint(world, kind="grading_run", **kw) -> str:
    """_mint() runs as rubrica_web; give DB_ROLE back to the MCP server afterwards."""
    try:
        return support.mint(world, kind, **kw)
    finally:
        world._patch.setenv("DB_ROLE", MCP_ROLE)


def _list(mcp, raw):
    return mcp.rpc("tools/list", token=raw)


def _assert_e_auth(resp):
    assert resp.status_code == 401
    assert resp.json() == {"error": "E_AUTH"}
    assert resp.headers["www-authenticate"] == "Bearer"


def _auth_denials(world) -> int:
    with world.owner.connect() as conn:
        return conn.scalar(
            text("SELECT count(*) FROM audit_log WHERE action = 'mcp_auth' AND decision = 'denied'")
        )


def _scope_denials(world) -> int:
    with world.owner.connect() as conn:
        return conn.scalar(
            text(
                "SELECT count(*) FROM audit_log WHERE decision = 'denied' "
                "AND reason_code = 'E_SCOPE' AND action LIKE 'tool:%'"
            )
        )


# --- E_AUTH: expired, revoked, wrong audience ----------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
def test_c32_expired_token_gets_e_auth(rubrica_db, mcp, kind):
    """Minted 40 minutes ago with the longest TTL its kind allows (10 or 30 minutes)."""
    ttl = tokens.DELEGATE_TTL if kind != "grading_run" else timedelta(minutes=30)
    raw = _mint(rubrica_db, kind, ttl=ttl, now=datetime.now(UTC) - timedelta(minutes=40))
    before = _auth_denials(rubrica_db)
    _assert_e_auth(_list(mcp, raw))
    assert _auth_denials(rubrica_db) == before + 1  # the refusal is audited


def test_c30_logout_revokes_the_students_token_at_the_next_call(rubrica_db, mcp):
    w = rubrica_db
    raw = _mint(w, "student_delegate")
    bob = _mint(w, "student_delegate", subject_id=w.ids["bob"])
    assert _list(mcp, raw).status_code == 200
    with _as(w, "rubrica_web", SessionContext("system", course_id=w.ids["course1"])) as db:
        assert tokens.revoke_for(db, user_id=w.ids["alice"]) >= 1
    _assert_e_auth(_list(mcp, raw))
    assert _list(mcp, bob).status_code == 200  # another student's session is untouched


def test_c30_run_end_revokes_the_run_token_at_the_next_call(rubrica_db, mcp):
    w = rubrica_db
    raw = _mint(w, "grading_run")
    assert mcp.call_tool(raw, "list_run_submissions", {})["isError"] is False
    run_ctx = SessionContext("grading_run", course_id=w.ids["course1"], run_id=w.ids["run1"])
    with _as(w, "rubrica_grading", run_ctx) as db:
        assert tokens.revoke_for(db, run_id=w.ids["run1"], actor_id="grading-agent") >= 1
    resp = mcp.rpc("tools/call", {"name": "list_run_submissions", "arguments": {}}, token=raw)
    _assert_e_auth(resp)


@pytest.mark.parametrize("kind", KINDS)
def test_c30_pause_revokes_every_token_of_the_course(rubrica_db, mcp, kind):
    """Pause as the web app does it: revoke_for(course_id=...)."""
    w = rubrica_db
    raw = _mint(w, kind)
    assert _list(mcp, raw).status_code == 200
    with _as(w, "rubrica_web", SessionContext("system", course_id=w.ids["course1"])) as db:
        assert tokens.revoke_for(db, course_id=w.ids["course1"]) >= 1
    _assert_e_auth(_list(mcp, raw))


@pytest.mark.parametrize("scope", ["course", "global"])
def test_c30_pause_flag_refuses_live_tokens_until_lifted(rubrica_db, mcp, scope):
    """The pause flag (D1 course_controls) and the kill switch stop unrevoked tokens too."""
    w = rubrica_db
    raw = _mint(w, "grading_run")
    where = "course_id = :c" if scope == "course" else "course_id IS NULL"
    with w.owner.begin() as conn:
        conn.execute(
            text(f"UPDATE course_controls SET agents_paused = true WHERE {where}"),
            {"c": w.ids["course1"]},
        )
    try:
        _assert_e_auth(_list(mcp, raw))
    finally:
        with w.owner.begin() as conn:
            conn.execute(text("UPDATE course_controls SET agents_paused = false"))
    assert _list(mcp, raw).status_code == 200


def test_c32_token_presented_to_another_audience_gets_e_auth(rubrica_db, mcp, monkeypatch):
    """A token minted for mcp-server is refused by a service whose audience is different."""
    raw = _mint(rubrica_db, "grading_run")
    monkeypatch.setenv("MCP_AUDIENCE", "web")
    _assert_e_auth(_list(mcp, raw))
    monkeypatch.setenv("MCP_AUDIENCE", tokens.AUDIENCE)
    assert _list(mcp, raw).status_code == 200


def test_c32_no_token_for_another_audience_can_be_stored(rubrica_db):
    """D1 holds only mcp-server tokens (CHECK audience = 'mcp-server'), so the MCP server
    can never be shown a valid token issued for another audience."""
    w = rubrica_db
    with pytest.raises(IntegrityError, match="audience"), w.owner.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO capability_tokens (id, token_hash, kind, subject_id, course_id, "
                "scopes, audience, expires_at) VALUES (gen_random_uuid(), :h, "
                "'student_delegate', :s, :c, ARRAY['get_my_feedback'], 'web', "
                "now() + interval '5 minutes')"
            ),
            {"h": "0" * 64, "s": w.ids["alice"], "c": w.ids["course1"]},
        )


# --- E_SCOPE: every kind against every tool outside its scopes -----------------------------


def test_c32_scope_matrix_covers_the_plans_student_cases():
    student_denied = set(ALL_TOOLS) - tokens.SCOPES["student_delegate"]
    assert {"store_proposed_grade", "propose_grade_change", "list_appeals"} <= student_denied


@pytest.mark.parametrize("kind", KINDS)
def test_c32_every_out_of_scope_tool_gets_e_scope(rubrica_db, mcp, kind):
    """Includes tools that aren't built yet (propose_grade_change, list_appeals): they must
    be E_SCOPE for the wrong kind before and after they exist."""
    raw = _mint(rubrica_db, kind)
    denied = [t for t in ALL_TOOLS if t not in tokens.SCOPES[kind]]
    before = _scope_denials(rubrica_db)
    codes = {}
    for name in denied:
        result = mcp.call_tool(raw, name, {})
        assert result["isError"] is True
        codes[name] = result["structuredContent"]["error"]
    assert codes == dict.fromkeys(denied, "E_SCOPE")
    # Every refusal is audited. Unregistered names are recorded as tool:unknown, so a name
    # the model made up never becomes an audit action.
    assert _scope_denials(rubrica_db) == before + len(denied)


def test_c32_a_narrowed_token_cannot_call_the_rest_of_its_kinds_tools(rubrica_db, mcp):
    raw = _mint(rubrica_db, "grading_run", scopes={"list_run_submissions"})
    out = mcp.call_tool(
        raw,
        "send_to_manual_queue",
        {"submission_id": str(rubrica_db.ids["s_alice_a1"]), "reason_code": "paused"},
    )
    assert out["structuredContent"] == {"error": "E_SCOPE"}
    assert mcp.call_tool(raw, "list_run_submissions", {})["isError"] is False


def test_c32_scope_check_runs_before_argument_validation(rubrica_db, mcp):
    """A student probing a grading tool learns only E_SCOPE, never what arguments it takes."""
    raw = _mint(rubrica_db, "student_delegate")
    out = mcp.call_tool(raw, "store_proposed_grade", {"score": 100})
    assert out["structuredContent"] == {"error": "E_SCOPE"}


# --- E_NOT_FOUND: a run token used on another run's rows -----------------------------------


def test_c21_run_token_with_another_runs_result_ids_gets_e_not_found(rubrica_db, mcp):
    w = rubrica_db
    raw = _mint(w, "grading_run")  # run1, assignment a1
    with support.graded_submission(w) as (_sub, r1, _r2):
        both_foreign = mcp.call_tool(
            raw,
            "store_proposed_grade",
            {"result_ids": [str(w.ids["r_alice_a2"]), str(w.ids["r_carol_a3"])]},
        )
        one_foreign = mcp.call_tool(
            raw, "store_proposed_grade", {"result_ids": [str(r1), str(w.ids["r_alice_a2"])]}
        )
    assert both_foreign["structuredContent"] == {"error": "E_NOT_FOUND"}
    assert one_foreign["structuredContent"] == {"error": "E_NOT_FOUND"}


def test_c21_run_token_cannot_queue_another_runs_submission(rubrica_db, mcp):
    w = rubrica_db
    raw = _mint(w, "grading_run")
    out = mcp.call_tool(
        raw,
        "send_to_manual_queue",
        {"submission_id": str(w.ids["s_alice_a2"]), "reason_code": "grader_error"},
    )
    assert out["structuredContent"] == {"error": "E_NOT_FOUND"}


# --- the token never leaks ------------------------------------------------------------------


def test_c32_token_never_appears_in_logs_or_audit(rubrica_db, mcp, monkeypatch, caplog):
    """Every path that logs or audits: allowed call, invalid args, scope error, internal
    error (log.exception with traceback), revoked token. The capture handler has no
    TokenMaskFilter, so this shows the code never logs the token, not just that it's masked."""
    w = rubrica_db
    raw = _mint(w, "grading_run")
    student = _mint(w, "student_delegate")

    def boom(db, token, args):
        raise RuntimeError("synthetic failure CANARY-T19-b5c2")

    caplog.set_level(logging.DEBUG)
    mcp.call_tool(raw, "list_run_submissions", {})
    mcp.call_tool(raw, "store_proposed_grade", {"result_ids": [raw, raw], "note": raw})
    mcp.call_tool(student, "store_proposed_grade", {})
    d = tools.TOOLS["list_run_submissions"]
    monkeypatch.setitem(tools.TOOLS, d.name, tools.ToolDef(d.name, d.scope, d.args_model, boom))
    internal = mcp.call_tool(raw, "list_run_submissions", {})
    with _as(w, "rubrica_web", SessionContext("system", course_id=w.ids["course1"])) as db:
        tokens.revoke_for(db, run_id=w.ids["run1"])
    _assert_e_auth(_list(mcp, raw))

    assert internal["structuredContent"] == {"error": "E_INTERNAL"}
    assert any("MCP tool list_run_submissions failed" in r.getMessage() for r in caplog.records)
    logged = caplog.text + "".join(str(r.args) for r in caplog.records)
    assert raw not in logged and student not in logged
    with w.owner.connect() as conn:
        audit_text = conn.scalar(text("SELECT string_agg(a::text, ' ') FROM audit_log a"))
        stored = conn.scalar(text("SELECT string_agg(c::text, ' ') FROM capability_tokens c"))
    assert raw not in audit_text and student not in audit_text
    assert raw not in stored and student not in stored


def test_c32_token_never_reaches_a_models_context(rubrica_db, monkeypatch):
    with gradable_assignment(rubrica_db, monkeypatch, {"alice": "Synthetic answer."}) as grading:
        grading.start()
        raw = grading.handed_over[0]["token"]
        prompts = [c.input_text() for c in grading.llm.recorder.calls]
    assert prompts and not any(raw in p for p in prompts)
