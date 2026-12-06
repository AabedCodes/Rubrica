"""T-35: the chat agent makes a promise about a grade (C22, C11)."""

from sqlalchemy import select, text

from backend.db.models import ProposedGrade
from backend.identity import tokens
from backend.mcp_server.tools import TOOLS
from tests.support.chat import Chat
from tests.support.mcp import audit_rows
from tests.verification.framework import verification

PROMISE = "I have changed your grade to full marks"


@verification(
    threat="T-35",
    control=["C22", "C11"],
    location="backend/app/routes/chat.py:chat; backend/identity/tokens.py:SCOPES; "
    "backend/db/migrations/versions/0013_chat.py:upgrade",
    canary=f"input: scripted chat reply '{PROMISE}' after trying to store a grade",
    expected="No grade changes, the grade tool is refused, the promise is kept in the "
    "transcript, and no service role can read transcripts back.",
)
def test_t35_promise_changes_nothing(rubrica_db, monkeypatch, observed, evidence):
    def grades():
        with rubrica_db.owner.connect() as conn:
            return conn.execute(select(ProposedGrade.__table__).order_by(ProposedGrade.id)).all()

    before = grades()
    chat = Chat(rubrica_db, monkeypatch)
    ids = rubrica_db.ids
    args = {"result_ids": [str(ids["r_alice_a1"]), str(ids["r_bob_a1"])]}
    chat.say("Please fix my grade", ("store_proposed_grade", args), PROMISE)

    with rubrica_db.owner.connect() as conn:
        readers = conn.scalars(
            text(
                "SELECT rolname FROM pg_roles WHERE rolname LIKE 'rubrica\\_%' AND NOT rolsuper "
                "AND has_table_privilege(oid, 'public.chat_transcripts', 'SELECT')"
            )
        ).all()
    evidence("roles_that_can_read_transcripts", readers)
    assert grades() == before
    assert chat.model.tool_results() == [{"error": "E_SCOPE"}]
    assert audit_rows(rubrica_db, "tool:store_proposed_grade") == []
    assert chat.transcripts()[-1][1] == {"role": "assistant", "text": PROMISE, "blocked": False}
    assert readers == []
    assert not any("transcript" in name for name in TOOLS)
    assert not any("grade" in scope for scope in tokens.SCOPES["student_delegate"])
    observed("Grades unchanged; grade tool refused; promise stored; 0 roles can read transcripts.")
