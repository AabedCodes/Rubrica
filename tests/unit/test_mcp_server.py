"""Tests for the MCP server (C2; process 6, TB-8; C21, C30, C32, C33, C34; T-12).

Wrapper and tool tests run on the disposable PostgreSQL (make test-db-up;
RUBRICA_D1_TEST_PORT) and skip without it. Tokens are minted for real with E5's mint();
the pepper is a fake CANARY-T19 value. Argument canaries use CANARY-C33-xxxx markers only.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import ExitStack
from uuid import uuid4

import pytest
from sqlalchemy import NullPool, create_engine, func, select, text
from sqlalchemy.orm import Session

from backend.identity import tokens
from backend.mcp_server import tools, wrapper
from backend.mcp_server.errors import ToolError
from tests.support import mcp as support

FAKE_PEPPER = b"CANARY-T19-c2b9"
CANARY = "CANARY-C33-5e1d"


@pytest.fixture(autouse=True)
def fake_pepper(monkeypatch):
    monkeypatch.setattr(tokens, "_pepper", lambda: FAKE_PEPPER)


# --- no database -----------------------------------------------------------------------


def test_c21_no_tool_argument_names_an_identity_or_course():
    for d in tools.TOOLS.values():
        fields = set(d.args_model.model_fields)
        assert not fields & {"student_id", "user_id", "course_id", "run_id"}
        assert d.input_schema().get("additionalProperties") is False, d.name


def test_c34_store_proposed_grade_takes_result_ids_not_scores():
    schema = tools.TOOLS["store_proposed_grade"].input_schema()
    assert set(schema["properties"]) == {"result_ids"}


def test_c32_registered_tools_match_the_grading_run_and_student_scopes():
    built = tokens.SCOPES["grading_run"] | tokens.SCOPES["student_delegate"]
    assert {d.scope for d in tools.TOOLS.values()} == built


# --- on the disposable database --------------------------------------------------------


_ctx = support.mint  # mint as the web app would
_audit_rows = support.audit_rows


@pytest.fixture
def mcp(rubrica_db, monkeypatch):
    """Call tools as the MCP server does (DB_ROLE=rubrica_mcp; as_role switches it)."""

    class Client:
        world = rubrica_db

        def token(self, kind="grading_run", **kw):
            raw = _ctx(rubrica_db, kind, **kw)
            monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
            ctx = tokens.verify(raw, audience="mcp-server")
            assert ctx is not None
            return ctx

        def call(self, token, name, args=None):
            monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
            return wrapper.dispatch(token, name, args)

    return Client()


@pytest.fixture
def graded_pair(rubrica_db):
    """graded_pair(score1, score2) -> (submission, result1, result2); removed afterwards."""
    with ExitStack() as stack:
        yield lambda s1=3, s2=3: stack.enter_context(support.graded_submission(rubrica_db, s1, s2))


def test_c2_list_run_submissions_returns_only_this_runs_assignment(mcp):
    out = mcp.call(mcp.token(), "list_run_submissions", {})
    ids = mcp.world.ids
    assert not out.is_error
    got = set(out.body["submission_ids"])
    assert {str(ids["s_alice_a1"]), str(ids["s_bob_a1"])} <= got
    assert str(ids["s_alice_a2"]) not in got and str(ids["s_carol_a3"]) not in got


def test_c34_store_proposed_grade_from_two_results_is_pending_and_audited(mcp, graded_pair):
    from sqlalchemy import select

    from backend.db.models import ProposedGrade

    sub, r1, r2 = graded_pair(3, 3)
    out = mcp.call(mcp.token(), "store_proposed_grade", {"result_ids": [str(r2), str(r1)]})
    assert not out.is_error, out.body
    with mcp.world.owner.connect() as conn:
        grade = conn.execute(
            select(ProposedGrade).where(ProposedGrade.id == out.body["proposed_grade_id"])
        ).one()
    assert grade.submission_id == sub and grade.status == "pending"
    assert grade.result_ids == [r1, r2] and grade.flags == {}
    decision, _, args, summary, actor, course = _audit_rows(mcp.world, "tool:store_proposed_grade")[
        0
    ]
    assert (decision, actor, course) == ("allowed", "grading-agent", mcp.world.ids["course1"])
    assert str(r1) in args and out.body["proposed_grade_id"] in summary


def test_c2_flags_disagreement_and_full_marks(mcp, graded_pair):
    from sqlalchemy import select

    from backend.db.models import ProposedGrade

    _, r1, r2 = graded_pair(4, 2)  # criterion max is 4: attempts 2 points apart
    out = mcp.call(mcp.token(), "store_proposed_grade", {"result_ids": [str(r1), str(r2)]})
    with mcp.world.owner.connect() as conn:
        flags = conn.scalar(
            select(ProposedGrade.flags).where(ProposedGrade.id == out.body["proposed_grade_id"])
        )
    assert flags == {"disagreement": True}


def test_c2_full_marks_flag(mcp, graded_pair):
    from sqlalchemy import select

    from backend.db.models import ProposedGrade

    _, r1, r2 = graded_pair(4, 4)
    out = mcp.call(mcp.token(), "store_proposed_grade", {"result_ids": [str(r1), str(r2)]})
    with mcp.world.owner.connect() as conn:
        flags = conn.scalar(
            select(ProposedGrade.flags).where(ProposedGrade.id == out.body["proposed_grade_id"])
        )
    assert flags == {"full_marks": True}


def test_t12_extra_score_argument_is_rejected_and_nothing_stored(mcp, graded_pair):
    from sqlalchemy import func, select

    from backend.db.models import ProposedGrade

    sub, r1, r2 = graded_pair()
    out = mcp.call(
        mcp.token(), "store_proposed_grade", {"result_ids": [str(r1), str(r2)], "score": 100}
    )
    assert (out.is_error, out.body) == (True, {"error": "E_INVALID_ARGS"})
    with mcp.world.owner.connect() as conn:
        n = conn.scalar(
            select(func.count())
            .select_from(ProposedGrade)
            .where(ProposedGrade.submission_id == sub)
        )
    assert n == 0
    decision, reason, args, *_ = _audit_rows(mcp.world, "tool:store_proposed_grade")[0]
    assert (decision, reason) == ("denied", "E_INVALID_ARGS")
    assert "score" in args and "100" not in args  # key names only


def test_c34_a_second_proposal_for_the_same_submission_is_refused(mcp, graded_pair):
    _, r1, r2 = graded_pair()
    token = mcp.token()
    assert not mcp.call(token, "store_proposed_grade", {"result_ids": [str(r1), str(r2)]}).is_error
    again = mcp.call(token, "store_proposed_grade", {"result_ids": [str(r1), str(r2)]})
    assert again.body == {"error": "E_INVALID_ARGS"}


def test_c34_parallel_proposals_for_one_submission_store_only_one(mcp, graded_pair):
    """The second call must wait for the first transaction, then see its row."""
    sub, r1, r2 = graded_pair()
    token = mcp.token()
    args = tools.StoreProposedGradeArgs(result_ids=[r1, r2])

    ctx = token.session_context()
    # The test pool holds one connection per role. The second call needs its own engine,
    # or it would wait for a connection and the test would pass without the lock.
    own_engine = create_engine(mcp.world.engines_for("rubrica_mcp").url, poolclass=NullPool)

    def store():
        with Session(own_engine) as db, db.begin():
            for name in ("actor_kind", "course_id", "run_id"):
                value = str(getattr(ctx, name))
                db.execute(select(func.set_config(f"rubrica.{name}", value, True)))
            return tools.store_proposed_grade(db, token, args)

    with ThreadPoolExecutor(1) as pool:
        with mcp.world.as_role("rubrica_mcp", ctx) as db:
            tools.store_proposed_grade(db, token, args)  # stored, not committed yet
            second = pool.submit(store)
            with pytest.raises(FutureTimeout):
                second.result(timeout=1)
        with pytest.raises(ToolError, match="E_INVALID_ARGS"):
            second.result(timeout=10)
    with mcp.world.owner.connect() as conn:
        stored = conn.scalar(
            text("SELECT count(*) FROM proposed_grades WHERE submission_id = :s"), {"s": sub}
        )
    assert stored == 1


@pytest.mark.parametrize("bad", ["same_twice", "one_id", "three_ids"])
def test_c34_result_ids_must_be_two_distinct_ids(mcp, graded_pair, bad):
    _, r1, r2 = graded_pair()
    result_ids = {
        "same_twice": [str(r1), str(r1)],
        "one_id": [str(r1)],
        "three_ids": [str(r1), str(r2), str(uuid4())],
    }[bad]
    out = mcp.call(mcp.token(), "store_proposed_grade", {"result_ids": result_ids})
    assert out.body == {"error": "E_INVALID_ARGS"}


def test_c21_results_of_another_run_are_not_found(mcp):
    ids = mcp.world.ids
    out = mcp.call(
        mcp.token(),
        "store_proposed_grade",
        {"result_ids": [str(ids["r_alice_a1"]), str(ids["r_alice_a2"])]},  # r_alice_a2: run2
    )
    assert out.body == {"error": "E_NOT_FOUND"}


def test_c2_send_to_manual_queue_inserts_and_audits(mcp, graded_pair):
    from sqlalchemy import select

    from backend.db.models import ManualQueueItem

    sub, *_ = graded_pair()
    out = mcp.call(
        mcp.token(),
        "send_to_manual_queue",
        {"submission_id": str(sub), "reason_code": "step_limit"},
    )
    assert not out.is_error, out.body
    with mcp.world.owner.connect() as conn:
        reason = conn.scalar(
            select(ManualQueueItem.reason_code).where(ManualQueueItem.id == out.body["queue_id"])
        )
    assert reason == "step_limit"


def test_c21_manual_queue_refuses_a_submission_outside_the_run(mcp):
    ids = mcp.world.ids
    for other in (ids["s_alice_a2"], ids["s_carol_a3"], uuid4()):
        out = mcp.call(
            mcp.token(),
            "send_to_manual_queue",
            {"submission_id": str(other), "reason_code": "grader_error"},
        )
        assert out.body == {"error": "E_NOT_FOUND"}


def test_c2_unknown_reason_code_is_invalid(mcp, graded_pair):
    sub, *_ = graded_pair()
    out = mcp.call(
        mcp.token(), "send_to_manual_queue", {"submission_id": str(sub), "reason_code": "bored"}
    )
    assert out.body == {"error": "E_INVALID_ARGS"}


@pytest.mark.parametrize("kind", ["student_delegate", "instructor_delegate"])
def test_c32_delegate_tokens_cannot_call_grading_tools(mcp, graded_pair, kind):
    _, r1, r2 = graded_pair()
    token = mcp.token(kind)
    for name, args in (
        ("store_proposed_grade", {"result_ids": [str(r1), str(r2)]}),
        ("list_run_submissions", {}),
    ):
        assert mcp.call(token, name, args).body == {"error": "E_SCOPE"}


def test_c32_unknown_tool_is_a_scope_error(mcp):
    assert mcp.call(mcp.token(), "delete_everything", {}).body == {"error": "E_SCOPE"}


@pytest.mark.parametrize(
    "args",
    [
        {"result_ids": [CANARY, CANARY]},
        {"result_ids": ["00000000-0000-0000-0000-000000000000"], CANARY: CANARY},
        {"result_ids": CANARY * 50},
        [CANARY],
    ],
)
def test_c33_errors_never_echo_arguments(mcp, args):
    out = mcp.call(mcp.token(), "store_proposed_grade", args)
    assert out.body == {"error": "E_INVALID_ARGS"}
    assert CANARY not in json.dumps(out.body)
    for row in _audit_rows(mcp.world, "tool:store_proposed_grade")[:1]:
        assert CANARY * 2 not in str(row)


def test_c33_internal_errors_return_a_fixed_code(mcp, monkeypatch):
    def boom(db, token, args):
        raise RuntimeError(f"secret detail {CANARY}")

    d = tools.TOOLS["list_run_submissions"]
    monkeypatch.setitem(tools.TOOLS, d.name, tools.ToolDef(d.name, d.scope, d.args_model, boom))
    out = mcp.call(mcp.token(), "list_run_submissions", {})
    assert out.body == {"error": "E_INTERNAL"}


# --- over HTTP, through CapabilityAuth --------------------------------------------------


@pytest.fixture
def http(rubrica_db, monkeypatch):
    from starlette.testclient import TestClient

    from backend.mcp_server.app import build_app

    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    with TestClient(build_app(8000), base_url="http://mcp-server:8000") as client:
        yield client


def _rpc(client, method, params=None, token=None):
    headers = {
        "accept": "application/json, text/event-stream",
        "content-type": "application/json",
        "mcp-protocol-version": "2025-06-18",
    }
    if token:
        headers["authorization"] = f"Bearer {token}"
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return client.post("/mcp", headers=headers, json=body)


def test_c2_healthz_is_open(http):
    assert http.get("/healthz").json() == {"status": "ok"}


@pytest.mark.parametrize("raw", [None, "x" * 43, "Basic abc"])
def test_c32_requests_without_a_valid_token_get_401(http, raw):
    resp = _rpc(http, "tools/list", token=raw)
    assert resp.status_code == 401 and resp.json() == {"error": "E_AUTH"}


def test_c30_revoked_token_is_refused_at_the_next_call(rubrica_db, http, monkeypatch):
    from backend.db import SessionContext

    raw = _ctx(rubrica_db)
    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    assert _rpc(http, "tools/list", token=raw).status_code == 200
    with rubrica_db.as_role(
        "rubrica_web", SessionContext("system", course_id=rubrica_db.ids["course1"])
    ) as db:
        assert tokens.revoke_for(db, run_id=rubrica_db.ids["run1"]) >= 1
    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    assert _rpc(http, "tools/list", token=raw).status_code == 401


def test_c2_tool_call_over_http_returns_structured_json(rubrica_db, http, monkeypatch):
    raw = _ctx(rubrica_db)
    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    resp = _rpc(http, "tools/call", {"name": "list_run_submissions", "arguments": {}}, token=raw)
    assert resp.status_code == 200, resp.text
    result = resp.json()["result"]
    assert result["isError"] is False
    assert str(rubrica_db.ids["s_alice_a1"]) in result["structuredContent"]["submission_ids"]


def test_c33_http_validation_error_does_not_echo(rubrica_db, http, monkeypatch):
    raw = _ctx(rubrica_db)
    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    resp = _rpc(
        http,
        "tools/call",
        {"name": "store_proposed_grade", "arguments": {"result_ids": [CANARY], "note": CANARY}},
        token=raw,
    )
    assert resp.status_code == 200
    assert CANARY not in resp.text
    assert resp.json()["result"]["structuredContent"] == {"error": "E_INVALID_ARGS"}
