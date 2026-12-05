"""Audit library: append rows to the hash-chained audit log D6 and verify the chain (E6, C11).

Writing: append() redacts free text and inserts one row in the caller's own transaction, so
the audit row commits or rolls back together with the action it records. It never computes
hashes: D's BEFORE INSERT trigger (migration 0008) locks audit_head, sets ts, prev_hash and
hash = sha256(prev_hash || (to_jsonb(row) - 'prev_hash' - 'hash')::text).

Verifying: verify_chain() recomputes every hash in Python from the stored rows, in (ts, id)
order, and compares the last one with audit_head. It deliberately does not call the
database's audit_event_hash() function, so a tampered function cannot vouch for itself.
"""

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from sqlalchemy import insert, text

from backend.db.models import AuditEvent

ActorKind = Literal["agent", "user", "system"]
Decision = Literal["allowed", "denied"]

REDACT_OVER = 64  # E6: strings longer than this become {"len", "sha256"}
GENESIS = "0" * 64  # prev_hash of the first row (migration 0008)
SUMMARY_TOKEN = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")  # IDs, codes and enum values


def _plain(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    return value


def redact(value: Any) -> Any:
    """Replace every string longer than 64 characters with its length and SHA-256 (§8).

    Applied recursively to dicts and lists; keys are kept as they are (field names).
    """
    value = _plain(value)
    if isinstance(value, str):
        if len(value) > REDACT_OVER:
            digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
            return {"len": len(value), "sha256": digest}
        return value
    if isinstance(value, Mapping):
        return {str(k): redact(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [redact(v) for v in value]
    return value


def check_summary(value: Any) -> Any:
    """result_summary holds IDs and counts only, never free text (§8). Raise otherwise."""
    value = _plain(value)
    if isinstance(value, str):
        if not SUMMARY_TOKEN.match(value):
            raise ValueError("result_summary may hold IDs, codes and counts only")
        return value
    if isinstance(value, Mapping):
        return {str(k): check_summary(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [check_summary(v) for v in value]
    if value is None or isinstance(value, bool | int | float):
        return value
    raise ValueError("result_summary may hold IDs, codes and counts only")


def append(
    db,
    *,
    actor_kind: ActorKind,
    actor_id: str,
    action: str,
    decision: Decision,
    on_behalf_of: UUID | None = None,
    course_id: UUID | None = None,
    args: Mapping[str, Any] | None = None,
    reason_code: str | None = None,
    result_summary: Mapping[str, Any] | None = None,
    model_id: str | None = None,
    prompt_version: str | None = None,
) -> UUID:
    """Insert one audit row in the caller's transaction `db` (a SQLAlchemy Session or
    Connection opened with backend.db.session for the service's own role); return its ID.

    Runtime roles have INSERT but no SELECT on audit_log (C31), so the ID is generated here
    instead of read back with RETURNING, and the chain hash is never returned.
    """
    if actor_kind not in ("agent", "user", "system"):
        raise ValueError("actor_kind must be agent, user or system")
    if decision not in ("allowed", "denied"):
        raise ValueError("decision must be allowed or denied")
    row_id = uuid4()
    db.execute(
        insert(AuditEvent.__table__).values(
            id=row_id,
            actor_kind=actor_kind,
            actor_id=actor_id,
            on_behalf_of=on_behalf_of,
            course_id=course_id,
            action=action,
            args_redacted=redact(dict(args or {})),
            decision=decision,
            reason_code=reason_code,
            result_summary=check_summary(dict(result_summary or {})),
            model_id=model_id,
            prompt_version=prompt_version,
            prev_hash="",  # replaced by the chain trigger (migration 0008)
            hash="",  # replaced by the chain trigger
        )
    )
    return row_id


@dataclass(frozen=True)
class ChainStatus:
    """Shape used by GET /courses/{id}/audit (§10.2) and scripts/verify_audit_chain.py."""

    status: Literal["intact", "broken"]
    rows_checked: int
    first_broken_row: str | None = None
    problem: str | None = None  # prev_hash_mismatch | hash_mismatch | head_mismatch

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"status": self.status, "rows_checked": self.rows_checked}
        if self.first_broken_row is not None:
            out["first_broken_row"] = self.first_broken_row
        if self.problem is not None:
            out["problem"] = self.problem
        return out


_ROWS = text("""
    SELECT id, prev_hash, hash, (to_jsonb(a) - 'prev_hash' - 'hash')::text AS body
    FROM audit_log a ORDER BY ts, id
""")


def _link(prior: str, body: str) -> str:
    return hashlib.sha256((prior + body).encode("utf-8")).hexdigest()


def verify_chain(conn, *, check_head: bool = True) -> ChainStatus:
    """Recompute the whole chain on `conn` (a role that can read every audit row, e.g. the
    owner in the nightly job and the T-32 test). Stops at the first broken row."""
    # The trigger hashes timestamps rendered in UTC; render them the same way.
    conn.execute(text("SET LOCAL timezone = 'UTC'"))
    prior = GENESIS
    checked = 0
    for row in conn.execute(_ROWS):
        if row.prev_hash != prior:
            return ChainStatus("broken", checked, str(row.id), "prev_hash_mismatch")
        if _link(prior, row.body) != row.hash:
            return ChainStatus("broken", checked, str(row.id), "hash_mismatch")
        prior = row.hash
        checked += 1
    if check_head:
        head = conn.execute(text("SELECT hash FROM audit_head WHERE singleton")).scalar_one()
        if head != prior:
            # Rows after the last one checked were removed (tail truncation).
            return ChainStatus("broken", checked, None, "head_mismatch")
    return ChainStatus("intact", checked)
