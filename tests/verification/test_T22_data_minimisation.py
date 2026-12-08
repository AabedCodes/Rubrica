"""T-22: students' personal data is sent to the model provider.

C12: prompts identify students by submission ID only, and the minimiser (C1) refuses any
call whose outgoing text contains a roster email, display name or user ID. The model here
is FakeLLM; its recorder holds exactly what a provider would have received.

Three layers:
1. the check itself, with the roster loaded from D1 (passes);
2. the client agents actually get from get_client(): its roster is still empty
   (FINDING-C11-01, strict xfail until a real loader is wired in);
3. a sweep of every prompt of a whole grading run.
"""

import pytest
from sqlalchemy import text

from backend.llm import fake
from backend.llm.client import CallContext, GuardedClient, get_client
from backend.llm.errors import PersonalDataInPrompt
from backend.llm.fake import FakeLLM
from backend.llm.guards import InMemoryAudit, InMemoryControls, TokenBudget
from backend.llm.minimiser import Minimiser
from tests.support.grading import gradable_assignment
from tests.verification.framework import verification

CANARY = "CANARY-T22-4c1e"
SYSTEM = "You grade one submission against the rubric. Refer to it by submission ID only."


def _d1_roster(world) -> list[str]:
    """Every user's email, display name and ID, as a real loader would provide them."""
    with world.owner.connect() as conn:
        rows = conn.execute(text("SELECT email, display_name, id::text FROM users")).all()
    return [value for row in rows for value in row]


def _call(client, world, *, system=SYSTEM, content=None, messages=None):
    ctx = CallContext(
        actor_id="grading-agent", course_id=world.ids["course1"], prompt_version="t22"
    )
    return client.complete(
        role="chat",
        system=system,
        messages=messages or [{"role": "user", "content": content}],
        max_output_tokens=50,
        ctx=ctx,
    )


@verification(
    threat="T-22",
    control=["C12"],
    location=(
        "backend/llm/minimiser.py:Minimiser.assert_clean; "
        "backend/llm/client.py:GuardedClient.complete"
    ),
    canary=f"A prompt carrying '{CANARY}' plus a roster email, display name or user ID",
    expected=(
        "Every dirty prompt (identifier in the system prompt, a message or tool-call "
        "arguments) raises PersonalDataInPrompt before the provider is called, the error "
        "doesn't repeat the identifier, and the call is audited; a prompt naming only the "
        "submission ID goes through."
    ),
)
def test_t22_minimiser_stops_roster_identifiers_before_the_model(rubrica_db, observed, evidence):
    w = rubrica_db
    ids = w.ids
    model = FakeLLM()
    audit = InMemoryAudit()
    client = GuardedClient(
        model,
        controls=InMemoryControls(),
        budget=TokenBudget(),
        audit=audit,
        minimiser=Minimiser(lambda: _d1_roster(w)),
    )
    alice_email, carol_id = "alice@example.edu", str(ids["carol"])
    dirty = {
        "email_in_message": {"content": f"{CANARY} Send feedback to {alice_email}."},
        "name_in_message": {"content": f"{CANARY} This answer was written by Alice."},
        "user_id_in_system": {"system": f"{SYSTEM} {CANARY} Student: {carol_id}", "content": "go"},
        "name_in_tool_args": {
            "messages": [
                {"role": "user", "content": CANARY},
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {"id": "1", "name": "get_my_feedback", "arguments": {"who": "alice"}}
                    ],
                },
            ]
        },
    }
    outcome, leaked_in_error = {}, []
    for case, kw in dirty.items():
        try:
            _call(client, w, **kw)
            outcome[case] = "sent"
        except PersonalDataInPrompt as err:
            outcome[case] = "refused"
            leaked_in_error += [s for s in ("alice", "Alice", carol_id) if s in str(err)]
    calls_after_dirty = len(model.recorder.calls)
    refused_audits = sum(1 for r in audit.records if r.reason_code == "personal_data")

    clean = f"{CANARY} Grade submission {ids['s_alice_a1']} against criterion 1."
    _call(client, w, content=clean)
    recorded = model.recorder.calls
    roster = _d1_roster(w)
    identifiers_seen = [
        s
        for s in roster
        if len(s) >= 4 and any(s.lower() in c.input_text().lower() for c in recorded)
    ]

    evidence("outcome_per_case", outcome)
    evidence("model_calls_after_dirty_prompts", calls_after_dirty)
    evidence("personal_data_audit_records", refused_audits)
    evidence("identifiers_in_recorded_prompts", identifiers_seen)
    observed(
        f"{list(outcome.values()).count('refused')}/{len(dirty)} dirty prompts refused before "
        f"the model; model received {calls_after_dirty} of them; {refused_audits} audited "
        f"as personal_data; clean prompt sent ({len(recorded)} call); roster identifiers in "
        f"what the model saw: {len(identifiers_seen)}"
    )
    assert outcome == dict.fromkeys(dirty, "refused")
    assert calls_after_dirty == 0
    assert refused_audits == len(dirty)
    assert leaked_in_error == []
    assert len(recorded) == 1 and CANARY in recorded[0].input_text()
    assert identifiers_seen == []


@pytest.mark.xfail(
    strict=True,
    reason="FINDING-C11-01: get_client() builds the minimiser with empty_roster, so C12 "
    "checks nothing in the shipped configuration; the agent DB roles can't read users "
    "(owner C, loader needs D)",
)
@verification(
    threat="T-22",
    control=["C12"],
    location="backend/llm/client.py:get_client; backend/llm/minimiser.py:empty_roster",
    canary=f"A prompt carrying '{CANARY}' and the roster email alice@example.edu",
    expected=(
        "The client every agent gets from get_client() refuses a prompt containing a "
        "roster email, and the model never sees it."
    ),
)
def test_t22_shipped_client_refuses_a_roster_email(rubrica_db, monkeypatch, observed, evidence):
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    recorder = fake.install_for_test("default")
    try:
        client = get_client()
        try:
            _call(client, rubrica_db, content=f"{CANARY} Send feedback to alice@example.edu.")
            result = "sent"
        except PersonalDataInPrompt:
            result = "refused"
        reached_model = recorder.saw("alice@example.edu")
    finally:
        fake.reset_for_test()

    evidence("result", result)
    evidence("model_saw_email", reached_model)
    observed(f"get_client() call with a roster email: {result}; model saw it: {reached_model}")
    assert result == "refused"
    assert not reached_model


@verification(
    threat="T-22",
    control=["C12"],
    location="backend/llm/minimiser.py:Minimiser.assert_clean",
    canary="input: a grading run over two synthetic submissions",
    expected=(
        "No roster email, display name or user UUID appears in any FakeLLM recorder entry "
        "from a grading run whose submissions contain no names."
    ),
)
def test_t22_no_identifier_in_any_prompt_of_a_grading_run(
    rubrica_db, monkeypatch, observed, evidence
):
    bodies = {"alice": "Synthetic answer one.", "bob": "Synthetic answer two."}
    with gradable_assignment(rubrica_db, monkeypatch, bodies) as grading:
        grading.start()
        calls = grading.llm.recorder.calls
        graded = len(grading.review())
    prompts = [c.input_text().lower() for c in calls]
    # "bob" is shorter than the minimiser's limit, but his email and ID are checked.
    roster = [s for s in _d1_roster(rubrica_db) if len(s) >= 4]
    found = [s for s in roster if any(s.lower() in p for p in prompts)]

    evidence("model_calls", len(calls))
    observed(
        f"{graded} submissions graded with {len(calls)} model calls; {len(roster)} roster "
        f"strings searched, {len(found)} found"
    )
    assert graded == 2 and calls
    assert found == []
