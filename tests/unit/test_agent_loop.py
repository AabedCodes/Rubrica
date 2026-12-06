"""Unit tests for the agent loop harness (C3; R1, C30, C32, C33, C21).

The model is FakeLLM; most tools are plain Python fakes. The MCP tests drive the real MCP
server app in-process (CapabilityAuth, wrapper, RLS) through the SDK's client.
"""

import json
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import httpx2
import pytest

from backend.agents.common.context import AgentContext
from backend.agents.common.loop import LimitHit, Limits, run_loop
from backend.agents.common.mcp_tools import McpTool, load_mcp_tools
from backend.identity import tokens
from backend.llm.client import GuardedClient
from backend.llm.errors import Paused
from backend.llm.fake import FakeLLM
from backend.llm.guards import InMemoryAudit, InMemoryControls, TokenBudget
from backend.llm.minimiser import Minimiser, empty_roster
from backend.llm.types import ToolSpec
from tests.support import mcp as support

COURSE = uuid4()
LIMITS = Limits(max_steps=5, max_seconds=60, max_output_tokens=200)


def write_script(tmp_path: Path, body: str) -> Path:
    (tmp_path / "s.yaml").write_text(body, encoding="utf-8")
    return tmp_path


def client_for(fake: FakeLLM, controls=None) -> GuardedClient:
    return GuardedClient(
        fake,
        controls=controls or InMemoryControls(),
        budget=TokenBudget(),
        audit=InMemoryAudit(),
        minimiser=Minimiser(empty_roster),
    )


def ctx(**kw) -> AgentContext:
    return AgentContext(
        actor_id="test-agent",
        course_id=COURSE,
        on_behalf_of=None,
        prompt_version="p",
        token="CANARY-T19-raw-token-value-0000000000000000",
        **kw,
    )


class EchoTool:
    def __init__(self, name="echo", result=None, raises=False):
        self.spec = ToolSpec(name, "Echo.", {"type": "object"})
        self.calls = []
        self._result = result
        self._raises = raises

    def run(self, arguments, ctx):
        self.calls.append(arguments)
        if self._raises:
            raise RuntimeError("secret detail CANARY-C33-77aa")
        return self._result if self._result is not None else {"echo": arguments}


def test_c3_tool_results_go_back_to_the_model_and_the_loop_ends_on_text(tmp_path):
    fake = FakeLLM(
        "s",
        write_script(
            tmp_path,
            """
- role: orchestrator
  once: true
  respond: {tool_calls: [{name: echo, arguments: {n: 1}}]}
- role: orchestrator
  when_input_contains: '"echo": {"n": 1}'
  respond: {text: done}
""",
        ),
    )
    steps, tool = [], EchoTool()
    messages = [{"role": "user", "content": "start"}]
    result = run_loop(
        client=client_for(fake),
        role="orchestrator",
        system="sys",
        messages=messages,
        tools={"echo": tool},
        limits=LIMITS,
        ctx=ctx(on_step=lambda step, msgs, out: steps.append((step, len(msgs)))),
    )
    assert (result.text, result.steps) == ("done", 2)
    assert tool.calls == [{"n": 1}]
    assert json.loads(messages[2]["content"]) == {"echo": {"n": 1}}
    assert steps == [(0, 3), (1, 4)]  # on_step after every step (transcripts)


def test_c3_endless_tool_calls_hit_the_step_limit(tmp_path):
    fake = FakeLLM(
        "s",
        write_script(
            tmp_path,
            "- role: orchestrator\n  respond: {tool_calls: [{name: echo, arguments: {}}]}\n",
        ),
    )
    with pytest.raises(LimitHit) as hit:
        run_loop(
            client=client_for(fake),
            role="orchestrator",
            system="sys",
            messages=[{"role": "user", "content": "go"}],
            tools={"echo": EchoTool()},
            limits=LIMITS,
            ctx=ctx(),
        )
    assert (hit.value.reason, hit.value.steps) == ("steps", 5)
    assert len(fake.recorder.calls) == 5


def test_c3_time_limit(tmp_path):
    fake = FakeLLM(
        "s",
        write_script(
            tmp_path,
            "- role: orchestrator\n  respond: {tool_calls: [{name: echo, arguments: {}}]}\n",
        ),
    )
    now = iter([0.0, 0.0, 61.0])
    with pytest.raises(LimitHit) as hit:
        run_loop(
            client=client_for(fake),
            role="orchestrator",
            system="sys",
            messages=[{"role": "user", "content": "go"}],
            tools={"echo": EchoTool()},
            limits=LIMITS,
            ctx=ctx(),
            clock=lambda: next(now),
        )
    assert (hit.value.reason, hit.value.steps) == ("time", 1)


def test_c32_tool_outside_the_allow_list_is_e_scope_without_a_call(tmp_path):
    fake = FakeLLM(
        "s",
        write_script(
            tmp_path,
            """
- role: orchestrator
  once: true
  respond: {tool_calls: [{name: store_proposed_grade, arguments: {score: 100}}]}
- role: orchestrator
  respond: {text: done}
""",
        ),
    )
    other = EchoTool("list_run_submissions")
    messages = [{"role": "user", "content": "go"}]
    run_loop(
        client=client_for(fake),
        role="orchestrator",
        system="sys",
        messages=messages,
        tools={"list_run_submissions": other},
        limits=LIMITS,
        ctx=ctx(),
    )
    assert json.loads(messages[2]["content"]) == {"error": "E_SCOPE"}
    assert other.calls == []


def test_c33_a_failing_tool_returns_a_fixed_code(tmp_path):
    fake = FakeLLM(
        "s",
        write_script(
            tmp_path,
            """
- role: orchestrator
  once: true
  respond: {tool_calls: [{name: echo, arguments: {}}]}
- role: orchestrator
  respond: {text: done}
""",
        ),
    )
    messages = [{"role": "user", "content": "go"}]
    run_loop(
        client=client_for(fake),
        role="orchestrator",
        system="sys",
        messages=messages,
        tools={"echo": EchoTool(raises=True)},
        limits=LIMITS,
        ctx=ctx(),
    )
    assert json.loads(messages[2]["content"]) == {"error": "E_INTERNAL"}
    assert "CANARY-C33" not in fake.recorder.calls[-1].input_text()


def test_c30_pause_stops_the_loop(tmp_path):
    fake = FakeLLM("default")
    controls = InMemoryControls()
    controls.paused_courses.add(COURSE)
    with pytest.raises(Paused):
        run_loop(
            client=client_for(fake, controls),
            role="orchestrator",
            system="sys",
            messages=[{"role": "user", "content": "go"}],
            tools={},
            limits=LIMITS,
            ctx=ctx(),
        )
    assert fake.recorder.calls == []


def test_c21_token_is_not_in_repr_or_in_anything_the_model_saw(tmp_path):
    c = ctx()
    fake = FakeLLM(
        "s",
        write_script(
            tmp_path,
            """
- role: orchestrator
  once: true
  respond: {tool_calls: [{name: echo, arguments: {}}]}
- role: orchestrator
  respond: {text: done}
""",
        ),
    )
    run_loop(
        client=client_for(fake),
        role="orchestrator",
        system="sys",
        messages=[{"role": "user", "content": "go"}],
        tools={"echo": EchoTool()},
        limits=LIMITS,
        ctx=c,
    )
    assert c.token not in repr(c)
    assert not fake.recorder.saw(c.token)


# --- MCP tools against the real server, in process -------------------------------------


@asynccontextmanager
async def asgi_transport():
    from backend.mcp_server.app import build_app

    app = build_app(8000)
    async with app.router.lifespan_context(app):
        yield httpx2.ASGITransport(app=app)


@pytest.fixture
def grading_ctx(rubrica_db, monkeypatch):
    monkeypatch.setattr(tokens, "_pepper", lambda: b"CANARY-T19-c3aa")
    raw = support.mint(rubrica_db)
    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    ids = rubrica_db.ids
    return AgentContext(
        actor_id="grading-agent",
        course_id=ids["course1"],
        on_behalf_of=ids["run1"],
        prompt_version="p",
        token=raw,
    )


def test_c3_mcp_tools_come_from_the_server_filtered_by_the_allow_list(rubrica_db, grading_ctx):
    tools = load_mcp_tools(
        grading_ctx, {"list_run_submissions", "open_appeal"}, transport_factory=asgi_transport
    )
    assert set(tools) == {"list_run_submissions"}  # open_appeal isn't served to this token
    result = tools["list_run_submissions"].run({}, grading_ctx)
    assert str(rubrica_db.ids["s_alice_a1"]) in result["submission_ids"]


def test_c33_mcp_errors_come_back_as_codes(rubrica_db, grading_ctx):
    spec = ToolSpec("store_proposed_grade", "", {})
    tool = McpTool(spec, transport_factory=asgi_transport)
    assert tool.run({"score": 100}, grading_ctx) == {"error": "E_INVALID_ARGS"}


def test_c30_revoked_token_gives_e_auth_at_the_next_call(rubrica_db, grading_ctx, monkeypatch):
    from backend.db import SessionContext

    tool = McpTool(ToolSpec("list_run_submissions", "", {}), transport_factory=asgi_transport)
    assert "submission_ids" in tool.run({}, grading_ctx)
    w = rubrica_db
    with w.as_role("rubrica_web", SessionContext("system", course_id=w.ids["course1"])) as db:
        tokens.revoke_for(db, run_id=w.ids["run1"])
    monkeypatch.setenv("DB_ROLE", "rubrica_mcp")
    assert tool.run({}, grading_ctx) == {"error": "E_AUTH"}
