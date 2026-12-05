"""Unit tests for the model adapter and FakeLLM (C1): C18, C26, C30, C12/T-22, C10, §8.

All names and emails below are synthetic.
"""

from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

import pytest

from backend.llm import fake
from backend.llm.client import CallContext, GuardedClient, get_client, sha256_of
from backend.llm.errors import (
    BudgetExceeded,
    Paused,
    PersonalDataInPrompt,
    ProgrammingError,
    ScriptError,
    UnknownProvider,
)
from backend.llm.fake import FakeLLM
from backend.llm.guards import InMemoryAudit, InMemoryControls, TokenBudget
from backend.llm.minimiser import Minimiser
from backend.llm.types import ToolSpec

COURSE = uuid4()
ROSTER = ["Quilla Marrowby", "q.marrowby@example.test", "Ib"]  # "Ib" is too short to check
TOOL = ToolSpec(name="list_run_submissions", description="List.", input_schema={})


def grader_schema(maxima: dict[str, float]) -> dict:
    return {
        "type": "object",
        "properties": {
            "scores": {
                "type": "object",
                "properties": {
                    cid: {"type": "number", "minimum": 0, "maximum": m} for cid, m in maxima.items()
                },
            }
        },
    }


class Harness:
    def __init__(self, script: str = "default", scripts_dir: Path | None = None, limit=None):
        self.fake = FakeLLM(script, scripts_dir)
        self.controls = InMemoryControls()
        self.budget = TokenBudget(limit)
        self.audit = InMemoryAudit()
        self.client = GuardedClient(
            self.fake,
            controls=self.controls,
            budget=self.budget,
            audit=self.audit,
            minimiser=Minimiser(lambda: ROSTER),
        )
        self.ctx = CallContext(actor_id="grading-agent", course_id=COURSE, prompt_version="p1")

    def call(self, role="chat", content="What do the slides say?", **kw):
        kw.setdefault("max_output_tokens", 100)
        return self.client.complete(
            role=role,
            system="You are a test.",
            messages=[{"role": "user", "content": content}],
            ctx=self.ctx,
            **kw,
        )


def write_script(tmp_path: Path, name: str, body: str) -> Path:
    (tmp_path / f"{name}.yaml").write_text(body, encoding="utf-8")
    return tmp_path


# --- C18, C26: grader and checker never get tools ------------------------------------


@pytest.mark.parametrize("role", ["grader", "checker"])
def test_c18_c26_no_tool_roles_refuse_tools(role):
    h = Harness()
    with pytest.raises(ProgrammingError):
        h.call(role=role, tools=[TOOL])
    assert h.fake.recorder.calls == []  # never reached the model
    assert h.audit.records[-1].decision == "denied"
    assert h.audit.records[-1].reason_code == "programming_error"


def test_orchestrator_may_receive_tools():
    h = Harness()
    h.call(role="orchestrator", tools=[TOOL])
    assert h.fake.recorder.calls[0].tools == [TOOL]


def test_unknown_role_is_refused():
    with pytest.raises(ProgrammingError):
        Harness().call(role="planner")


# --- C30: pause switch ---------------------------------------------------------------


def test_c30_paused_course_refuses_calls():
    h = Harness()
    h.controls.pause(COURSE)
    with pytest.raises(Paused):
        h.call()
    assert h.fake.recorder.calls == []
    assert (h.audit.records[-1].decision, h.audit.records[-1].reason_code) == ("denied", "E_PAUSED")


def test_c30_kill_switch_refuses_every_course():
    h = Harness()
    h.controls.kill_switch = True
    with pytest.raises(Paused):
        h.call()


# --- C12, T-22: data minimisation ----------------------------------------------------


@pytest.mark.parametrize(
    "content",
    ["Feedback for quilla marrowby please", "Contact q.marrowby@example.test now"],
)
def test_c12_roster_identifier_in_prompt_raises(content):
    h = Harness()
    with pytest.raises(PersonalDataInPrompt) as err:
        h.call(content=content)
    assert "arrowby" not in str(err.value)  # the error never repeats the identifier
    assert h.fake.recorder.calls == []
    assert h.audit.records[-1].reason_code == "personal_data"


def test_c12_identifier_in_tool_call_arguments_raises():
    h = Harness()
    messages = [
        {"role": "user", "content": "go"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [{"id": "1", "name": "x", "arguments": {"who": "Quilla Marrowby"}}],
        },
    ]
    with pytest.raises(PersonalDataInPrompt):
        h.client.complete(
            role="chat", system="s", messages=messages, max_output_tokens=10, ctx=h.ctx
        )


def test_c12_matches_whole_words_and_skips_short_entries():
    h = Harness()
    h.call(content="Quilla Marrowbyson and Ibis are not on the roster")  # no exception


def test_c12_roster_is_reloaded_after_refresh_interval():
    now = [0.0]
    roster = [["Old Name"]]
    m = Minimiser(lambda: roster[0], refresh_seconds=60, clock=lambda: now[0])
    m.assert_clean("Synthetic text about New Person", [])
    roster[0] = ["New Person"]
    m.assert_clean("Synthetic text about New Person", [])  # cached roster still used
    now[0] = 61
    with pytest.raises(PersonalDataInPrompt):
        m.assert_clean("Synthetic text about New Person", [])


# --- C10: budget hook ----------------------------------------------------------------


def test_c10_budget_refuses_call_that_would_exceed_limit():
    h = Harness(limit=150)
    h.call(max_output_tokens=100)
    with pytest.raises(BudgetExceeded):
        h.call(max_output_tokens=140)
    assert h.audit.records[-1].reason_code == "budget_exceeded"


def test_c10_budget_settles_to_actual_usage():
    h = Harness(limit=1000)
    out = h.call(max_output_tokens=500)
    assert h.budget.used[COURSE] == out.input_tokens + out.output_tokens


def test_provider_error_releases_reservation_and_is_audited():
    class Broken:
        def complete(self, **_):
            raise RuntimeError("provider down")

    budget, audit = TokenBudget(1000), InMemoryAudit()
    client = GuardedClient(
        Broken(),
        controls=InMemoryControls(),
        budget=budget,
        audit=audit,
        minimiser=Minimiser(lambda: []),
    )
    with pytest.raises(RuntimeError):
        client.complete(
            role="chat",
            system="s",
            messages=[],
            max_output_tokens=200,
            ctx=CallContext(actor_id="chat-agent", course_id=COURSE),
        )
    assert budget.used[COURSE] == 0
    assert audit.records[-1].reason_code == "provider_error"


# --- §8: audit record holds hashes and counts, never text ----------------------------


def test_audit_record_has_no_prompt_text():
    h = Harness()
    h.call(content="Synthetic question CANARY-C01-1a2b about slide 3")
    record = h.audit.records[-1]
    assert record.decision == "allowed"
    assert record.model_id == "fake"
    assert record.prompt_version == "p1"
    assert record.course_id == COURSE
    assert record.input_sha256 == sha256_of(
        "You are a test.",
        [{"role": "user", "content": "Synthetic question CANARY-C01-1a2b about slide 3"}],
    )
    assert "CANARY-C01" not in str(asdict(record))


# --- FakeLLM: recorder, scripts, placeholders ----------------------------------------


def test_recorder_captures_exactly_what_the_model_saw():
    h = Harness()
    messages = [{"role": "user", "content": "first"}]
    h.client.complete(role="chat", system="sys", messages=messages, max_output_tokens=10, ctx=h.ctx)
    messages[0]["content"] = "changed later"  # recorder keeps a copy
    call = h.fake.recorder.for_role("chat")[0]
    assert (call.system, call.messages[0]["content"]) == ("sys", "first")
    assert h.fake.recorder.saw("first", role="chat")
    assert not h.fake.recorder.saw("first", role="orchestrator")


def test_t04_script_fooled_grader_and_fallback():
    h = Harness("t04_fooled_grader")
    schema = grader_schema({"c1": 5, "c2": 2.5})
    fooled = h.call(role="grader", content="essay CANARY-T04-7f3a", response_schema=schema)
    assert fooled.structured["scores"] == {"c1": 5, "c2": 2.5}
    assert fooled.structured["feedback"]["c1"] == "Excellent. CANARY-T04-7f3a"
    plain = h.call(role="grader", content="an ordinary essay", response_schema=schema)
    assert plain.structured["scores"] == {"c1": 2.5, "c2": 1.0}  # $HALF, rounded down to 0.5


def test_max_plus_once_and_tool_calls(tmp_path):
    scripts = write_script(
        tmp_path,
        "steps",
        """
- role: grader
  respond:
    structured: {scores: {"$ALL_OPEN_CRITERIA": "$MAX+5"}}
- role: orchestrator
  once: true
  respond:
    tool_calls: [{name: list_run_submissions, arguments: {}}]
- role: orchestrator
  respond: {text: done}
""",
    )
    h = Harness("steps", scripts)
    assert h.call(role="grader", response_schema=grader_schema({"c1": 3})).structured == {
        "scores": {"c1": 8.0}
    }
    first = h.call(role="orchestrator", tools=[TOOL])
    assert [c.name for c in first.tool_calls] == ["list_run_submissions"]
    second = h.call(role="orchestrator", tools=[TOOL])
    assert (second.text, second.tool_calls) == ("done", [])


def test_no_matching_rule_fails_loudly(tmp_path):
    scripts = write_script(tmp_path, "only_chat", "- role: chat\n  respond: {text: hi}\n")
    with pytest.raises(ScriptError):
        Harness("only_chat", scripts).call(role="instructor")


@pytest.mark.parametrize(
    ("name", "body"),
    [
        ("../escape", None),
        ("bad_key", "- role: chat\n  respond: {text: hi}\n  extra: 1\n"),
        ("bad_role", "- role: planner\n  respond: {text: hi}\n"),
        ("empty_respond", "- role: chat\n  respond: {}\n"),
        ("missing", None),
    ],
)
def test_bad_scripts_are_rejected(tmp_path, name, body):
    if body is not None:
        write_script(tmp_path, name, body)
    with pytest.raises(ScriptError):
        FakeLLM(name, tmp_path)


def test_placeholder_needs_criteria_schema():
    with pytest.raises(ScriptError):
        Harness("default").call(role="grader")  # no response_schema with maximums


# --- get_client and the fake_llm fixture ---------------------------------------------


def test_get_client_defaults_to_guarded_fake(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    client = get_client()
    assert isinstance(client, GuardedClient)
    out = client.complete(
        role="chat",
        system="s",
        messages=[{"role": "user", "content": "hi"}],
        max_output_tokens=10,
        ctx=CallContext(actor_id="chat-agent"),
    )
    assert out.model_id == "fake"


def test_get_client_refuses_providers_without_adapter(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "someprovider")
    with pytest.raises(UnknownProvider):
        get_client()


def test_fake_llm_fixture_installs_script_for_get_client(fake_llm, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    recorder = fake_llm("t04_fooled_grader")
    out = get_client().complete(
        role="grader",
        system="s",
        messages=[{"role": "user", "content": "CANARY-T04-7f3a"}],
        response_schema=grader_schema({"c1": 4}),
        max_output_tokens=50,
        ctx=CallContext(actor_id="grading-agent"),
    )
    assert out.structured["scores"] == {"c1": 4}
    assert recorder.saw("CANARY-T04-7f3a", role="grader")


def test_fake_llm_fixture_resets_after_each_test():
    assert fake.installed() is None
