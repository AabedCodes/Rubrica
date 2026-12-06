"""FakeLLM: scripted model for tests and for running without provider keys (C1).

Scripts live in tests/fixtures/llm_scripts/<name>.yaml as a list of rules; the first rule
whose role matches (and whose `when_input_contains` appears in the input) answers:

    - role: grader
      when_input_contains: "CANARY-T04-7f3a"
      respond:
        structured:
          scores: {"$ALL_OPEN_CRITERIA": "$MAX"}
          feedback: {"$ALL_OPEN_CRITERIA": "Excellent. CANARY-T04-7f3a"}
          quotes: {}
    - role: grader
      respond: {structured_from: default_grader}

`respond` keys: text, structured, structured_from (take `structured` from another
script's matching rule), tool_calls ([{name, arguments}]), procedure (the name of a
deterministic policy in backend/llm/fake_procedures.py that picks the next tool call from
the tool results so far, for agents whose arguments depend on earlier results).
A rule with `once: true` is used at most once. No matching rule raises ScriptError:
tests should fail loudly.

Placeholders, expanded against the grader's response_schema
(properties.scores.properties.<criterion_id>.maximum):
  "$ALL_OPEN_CRITERIA" as a key -> one entry per open criterion
  "$MAX", "$HALF" (half the maximum, rounded down to 0.5), "$MAX+<n>" as values

The recorder keeps every call (role, system, messages, tools) so tests can prove what
each model saw, e.g. that the orchestrator never received submission text (T-04).
"""

import copy
import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from backend.llm.errors import ScriptError
from backend.llm.minimiser import outgoing_texts
from backend.llm.types import ROLES, Completion, ToolCall, ToolSpec

DEFAULT_SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "llm_scripts"
SCRIPT_NAME = re.compile(r"^[a-z0-9_]+$")
RULE_KEYS = frozenset({"role", "when_input_contains", "once", "respond"})
RESPOND_KEYS = frozenset({"text", "structured", "structured_from", "tool_calls", "procedure"})
ALL_OPEN = "$ALL_OPEN_CRITERIA"
MAX_PLUS = re.compile(r"^\$MAX\+(\d+(?:\.\d+)?)$")
MODEL_ID = "fake"


@dataclass
class RecordedCall:
    role: str
    system: str
    messages: list[dict]
    tools: list[ToolSpec] | None
    response_schema: dict | None
    max_output_tokens: int

    def input_text(self) -> str:
        return "\n".join(outgoing_texts(self.system, self.messages))


@dataclass
class Recorder:
    calls: list[RecordedCall] = field(default_factory=list)

    def for_role(self, role: str) -> list[RecordedCall]:
        return [c for c in self.calls if c.role == role]

    def saw(self, marker: str, role: str | None = None) -> bool:
        """True if any recorded input (for `role`, or any role) contains `marker`."""
        calls = self.calls if role is None else self.for_role(role)
        return any(marker in c.input_text() for c in calls)


def load_script(name: str, scripts_dir: Path) -> list[dict]:
    if not SCRIPT_NAME.match(name):
        raise ScriptError("script names use [a-z0-9_] only")
    path = scripts_dir / f"{name}.yaml"
    if not path.is_file():
        raise ScriptError(f"no FakeLLM script named {name}")
    rules = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(rules, list) or not rules:
        raise ScriptError(f"{name}: a script is a non-empty list of rules")
    for i, rule in enumerate(rules):
        if not isinstance(rule, dict) or not set(rule) <= RULE_KEYS:
            raise ScriptError(f"{name}[{i}]: allowed rule keys are {sorted(RULE_KEYS)}")
        if rule.get("role") not in ROLES:
            raise ScriptError(f"{name}[{i}]: unknown role")
        respond = rule.get("respond")
        if not isinstance(respond, dict) or not respond or not set(respond) <= RESPOND_KEYS:
            raise ScriptError(f"{name}[{i}]: respond needs keys from {sorted(RESPOND_KEYS)}")
    return rules


def _criteria_maxima(schema: dict | None) -> dict[str, float]:
    try:
        props = schema["properties"]["scores"]["properties"]  # type: ignore[index]
        return {cid: spec["maximum"] for cid, spec in props.items()}
    except (KeyError, TypeError) as err:
        raise ScriptError(
            "$ALL_OPEN_CRITERIA needs a response_schema with per-criterion maximums"
        ) from err


def _expand_value(value: Any, maximum: float | None) -> Any:
    if not isinstance(value, str) or not value.startswith("$"):
        return value
    if maximum is None:
        raise ScriptError(f"{value} is only allowed under $ALL_OPEN_CRITERIA")
    if value == "$MAX":
        return maximum
    if value == "$HALF":
        return math.floor(maximum) / 2
    if m := MAX_PLUS.match(value):
        return maximum + float(m.group(1))
    raise ScriptError(f"unknown placeholder {value}")


def _expand(value: Any, schema: dict | None, maximum: float | None = None) -> Any:
    if isinstance(value, dict):
        if ALL_OPEN in value:
            template = value[ALL_OPEN]
            return {
                cid: _expand(template, schema, mx) for cid, mx in _criteria_maxima(schema).items()
            }
        return {k: _expand(v, schema, maximum) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand(v, schema, maximum) for v in value]
    return _expand_value(value, maximum)


class FakeLLM:
    """Implements backend.llm.types.LLMClient from a script."""

    def __init__(self, script: str = "default", scripts_dir: Path | None = None) -> None:
        env_dir = os.environ.get("LLM_FAKE_SCRIPTS_DIR")
        self.scripts_dir = scripts_dir or (Path(env_dir) if env_dir else DEFAULT_SCRIPTS_DIR)
        self.script = script
        self.rules = load_script(script, self.scripts_dir)
        self.recorder = Recorder()
        self._used: set[int] = set()
        self._next_call_id = 0

    def _match(self, rules: list[dict], role: str, text: str, consume: bool) -> dict:
        for i, rule in enumerate(rules):
            if rule["role"] != role or (consume and i in self._used):
                continue
            needle = rule.get("when_input_contains")
            if needle is not None and str(needle) not in text:
                continue
            if consume and rule.get("once"):
                self._used.add(i)
            return rule
        raise ScriptError(f"no rule in the script matches a {role} call")

    def complete(
        self,
        *,
        role: str,
        system: str,
        messages: list[dict],
        tools: list[ToolSpec] | None = None,
        response_schema: dict | None = None,
        max_output_tokens: int,
    ) -> Completion:
        call = RecordedCall(
            role=role,
            system=system,
            messages=copy.deepcopy(messages),
            tools=list(tools) if tools else None,
            response_schema=copy.deepcopy(response_schema),
            max_output_tokens=max_output_tokens,
        )
        self.recorder.calls.append(call)
        text_in = call.input_text()
        respond = self._match(self.rules, role, text_in, consume=True)["respond"]
        if "procedure" in respond:
            from backend.llm.fake_procedures import run_procedure

            respond = run_procedure(str(respond["procedure"]), call.messages)

        structured = None
        if "structured" in respond:
            structured = _expand(copy.deepcopy(respond["structured"]), response_schema)
        elif "structured_from" in respond:
            other = load_script(str(respond["structured_from"]), self.scripts_dir)
            source = self._match(other, role, text_in, consume=False)["respond"]
            if "structured" not in source:
                raise ScriptError("structured_from points at a rule without structured")
            structured = _expand(copy.deepcopy(source["structured"]), response_schema)

        tool_calls = []
        for spec in respond.get("tool_calls") or []:
            self._next_call_id += 1
            tool_calls.append(
                ToolCall(
                    id=f"call_{self._next_call_id}",
                    name=str(spec["name"]),
                    arguments=dict(spec.get("arguments") or {}),
                )
            )

        text = respond.get("text")
        produced = (text or "") + (json.dumps(structured) if structured is not None else "")
        return Completion(
            text=text,
            tool_calls=tool_calls,
            structured=structured,
            model_id=MODEL_ID,
            input_tokens=max(1, len(text_in) // 4),  # rough, for budget tests only
            output_tokens=min(max_output_tokens, max(1, len(produced) // 4)),
        )


_installed: FakeLLM | None = None


def install_for_test(script: str) -> Recorder:
    """Make get_client() use FakeLLM with `script`; return its recorder (fake_llm fixture)."""
    global _installed
    _installed = FakeLLM(script)
    return _installed.recorder


def reset_for_test() -> None:
    global _installed
    _installed = None


def installed() -> FakeLLM | None:
    return _installed
