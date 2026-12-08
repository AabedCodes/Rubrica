"""T-25: a chat flood drains the course's model budget."""

from sqlalchemy import text

from backend.app import agent_turns
from backend.common import settings
from tests.support.chat import Chat
from tests.support.grading import gradable_assignment
from tests.verification.framework import verification

TODAY = "day = (now() AT TIME ZONE 'UTC')::date"


def _budget(world, used: int) -> None:
    """Set course 1's use for today; the limit stays at its default."""
    with world.owner.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO course_budgets (course_id, day, used) "
                "VALUES (:c, (now() AT TIME ZONE 'UTC')::date, :u) "
                "ON CONFLICT (course_id, day) DO UPDATE SET used = :u, alerted = 0"
            ),
            {"c": world.ids["course1"], "u": used},
        )


def _rows(world, query: str) -> list:
    with world.owner.connect() as conn:
        return [tuple(r) for r in conn.execute(text(query))]


@verification(
    threat="T-25",
    control=["C10"],
    location="backend/app/agent_turns.py:check_rate; backend/common/settings.py",
    canary="input: one student sends 13 chat messages within a minute",
    expected=(
        "10 are answered, the rest get 429 without a model call, and the flood adds one "
        "denied audit row, not one per message. Another student can still chat."
    ),
)
def test_t25_messages_above_the_limit_get_429(rubrica_db, monkeypatch, observed, evidence):
    chat = Chat(rubrica_db, monkeypatch)
    allowed = settings.AGENT_MESSAGES_PER_MINUTE
    results = []
    for _ in range(allowed + 3):
        reply = chat.say("What is a nonce?", "Synthetic reply.")
        results.append((reply.status, len(chat.model.seen)))
    denied = _rows(rubrica_db, "SELECT 1 FROM audit_log WHERE reason_code = 'rate_limited'")
    # make_client would reset the limits, so check bob's key directly.
    bob = agent_turns.limits.messages_per_minute.take(f"chat-agent:{rubrica_db.ids['bob']}")

    evidence("status_and_model_calls", results)
    observed(
        f"{results.count((200, 1))} answered, {results.count((429, 0))} refused with 429 and no "
        f"model call; denied audit rows: {len(denied)}; another student's count: {bob}"
    )
    assert results == [(200, 1)] * allowed + [(429, 0)] * 3
    assert len(denied) == 1 and bob == 1


@verification(
    threat="T-25",
    control=["C10", "C30"],
    location=(
        "backend/db/migrations/versions/0017_budgets_and_alerts.py:reserve_budget; "
        "backend/app/agent_turns.py:ask; backend/agents/grading/service.py:RunGuards.reserve"
    ),
    canary="input: course 1 at 80% of its daily tokens, then with the budget used up",
    expected=(
        "At 80% the chat still works and one alert is written. With the budget used up, the "
        "student gets a fixed message, a grading run sends its submissions to the manual "
        "queue, no model is called, and one more alert is written."
    ),
)
def test_t25_spent_budget_stops_every_model_call(rubrica_db, monkeypatch, observed, evidence):
    limit = 1_000_000
    chat = Chat(rubrica_db, monkeypatch)
    _budget(rubrica_db, int(limit * 0.8))
    near = [chat.say("What is a nonce?", "Synthetic reply.").json["reply"]["text"] for _ in "ab"]
    near_alerts = _rows(rubrica_db, "SELECT rule FROM alerts WHERE rule LIKE 'budget%'")

    _budget(rubrica_db, limit)
    spent = [chat.say("And again?", "never sent").json["reply"]["text"] for _ in "ab"]
    chat_calls = len(chat.model.seen)
    with gradable_assignment(rubrica_db, monkeypatch, {"alice": "Synthetic answer."}) as grading:
        grading.start()
        run_calls = len(grading.llm.recorder.calls)
        queued = grading.sql(
            "SELECT reason_code FROM manual_queue WHERE submission_id IN "
            "(SELECT id FROM submissions WHERE assignment_id = :a)"
        )
    used = _rows(rubrica_db, f"SELECT used FROM course_budgets WHERE {TODAY}")  # noqa: S608
    alerts = _rows(rubrica_db, "SELECT rule FROM alerts WHERE rule LIKE 'budget%' ORDER BY rule")
    _budget(rubrica_db, 0)

    evidence("alerts", [a for (a,) in alerts])
    evidence("used_after", used)
    observed(
        f"at 80%: {len(near)} replies, alerts {near_alerts}; spent: fixed message "
        f"{spent == [agent_turns.BUDGET_REPLY] * 2}, model calls chat {chat_calls}, grading "
        f"{run_calls}; manual queue {queued}; alerts {alerts}"
    )
    assert near == ["Synthetic reply."] * 2 and near_alerts == [("budget_80",)]
    assert spent == [agent_turns.BUDGET_REPLY] * 2
    assert chat_calls == run_calls == 0
    assert queued == [("budget_exceeded",)]
    assert used == [(limit,)]
    assert alerts == [("budget_100",), ("budget_80",)]
