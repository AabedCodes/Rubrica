"""The one path every MCP tool call takes (01-interfaces.md §5; C21, C31, C33; TB-8).

dispatch() runs, in order, for every tool:
1. scope: the tool exists and is in the token's scopes, else E_SCOPE;
2. arguments: the tool's Pydantic model (extra="forbid", bounded), else E_INVALID_ARGS;
3. an RLS session as rubrica_mcp in the token's own context (process 6 -> D1);
4. the tool;
5. an audit row (D6) in the same transaction, so a result is never stored without its record.

On any failure the tool's transaction is rolled back and a "denied" audit row is written in
a fresh transaction. The caller gets {"error": "<code>"} only: no exception text, no argument
echo (C33), because whatever we return is read by a model.
"""

import logging
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from backend.common import audit
from backend.db.session import session
from backend.identity.tokens import TokenContext
from backend.mcp_server.errors import ErrorCode, ToolError, error_body
from backend.mcp_server.tools import TOOLS

log = logging.getLogger(__name__)

DB_ROLE = "rubrica_mcp"
MAX_ARG_KEYS = 16

ACTOR_IDS = {  # §8 actor_id for agents: which agent acted, not which model
    "grading_run": "grading-agent",
    "student_delegate": "chat-agent",
    "instructor_delegate": "instructor-agent",
}


@dataclass(frozen=True)
class CallOutcome:
    body: dict[str, Any]
    is_error: bool


def _audit(db, token: TokenContext, tool: str, decision, *, args=None, reason=None, summary=None):
    audit.append(
        db,
        actor_kind="agent",
        actor_id=ACTOR_IDS[token.kind],
        action=f"tool:{tool}"[:64],
        decision=decision,
        on_behalf_of=token.subject_id or token.run_id,
        course_id=token.course_id,
        args=args,
        reason_code=reason,
        result_summary=summary,
    )


def _deny(token: TokenContext, tool: str, code: ErrorCode, args=None) -> CallOutcome:
    try:
        with session(DB_ROLE, token.session_context()) as db:
            _audit(
                db, token, tool if tool in TOOLS else "unknown", "denied", args=args, reason=code
            )
    except Exception:  # the refusal stands even if its audit row can't be written
        log.exception("audit of a denied MCP call failed (token %s)", token.token_id)
    return CallOutcome(error_body(code), is_error=True)


def dispatch(token: TokenContext, name: str, raw_args: Any) -> CallOutcome:
    tool = TOOLS.get(name)
    if tool is None or tool.scope not in token.scopes:
        return _deny(token, name, "E_SCOPE")

    if raw_args is None:
        raw_args = {}
    if not isinstance(raw_args, dict) or len(raw_args) > MAX_ARG_KEYS:
        return _deny(token, name, "E_INVALID_ARGS")
    try:
        args = tool.args_model.model_validate(raw_args)
    except ValidationError:
        # Audit only the key names: values may be injection text (C33).
        return _deny(token, name, "E_INVALID_ARGS", args={"keys": sorted(map(str, raw_args))[:16]})
    logged_args = args.model_dump(mode="json")

    try:
        with session(DB_ROLE, token.session_context()) as db:
            result = tool.fn(db, token, args)
            _audit(db, token, name, "allowed", args=logged_args, summary=tool.summary(result))
    except ToolError as e:
        return _deny(token, name, e.code, args=logged_args)
    except Exception:
        log.exception("MCP tool %s failed (token %s)", name, token.token_id)
        return _deny(token, name, "E_INTERNAL", args=logged_args)
    return CallOutcome(result, is_error=False)
