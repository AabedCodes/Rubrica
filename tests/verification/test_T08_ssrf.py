"""Verify per-hop URL validation and the persisted denial (C06)."""

from hashlib import sha256
from unittest.mock import MagicMock
from uuid import UUID

from sqlalchemy import select

from backend.db import SessionContext
from backend.db.models import AuditEvent, WebSnapshot
from backend.fetcher import transport
from backend.fetcher.service import record_citation
from tests.verification.framework import verification


@verification(
    threat="T-08",
    control="C06",
    location="backend/fetcher/url_policy.py:check_url; "
    "backend/fetcher/transport.py:fetch_citation; backend/fetcher/service.py:record_citation",
    canary="input: simulated public HTTPS response redirecting to a non-public DNS answer",
    expected="The redirect is validated before a second proxy connection. "
    "The fetcher stores a blocked snapshot and a redacted denial event.",
)
def test_t08_redirect_is_rechecked_and_denied_before_following(
    rubrica_db, monkeypatch, observed, evidence
):
    world = rubrica_db
    first = "https://public.example.edu/citation"
    target = "https://restricted.example.edu/citation"
    connection = MagicMock()
    response = connection.getresponse.return_value.__enter__.return_value
    response.status = 302
    response.getheader.return_value = target
    proxy = MagicMock(return_value=connection)
    resolve = MagicMock(side_effect=[("93.184.216.34",), ("192.0.2.10",)])
    monkeypatch.setattr(transport, "HTTPConnection", proxy)
    monkeypatch.setattr(transport, "create_default_context", MagicMock())
    monkeypatch.setattr(transport, "resolve_for_fetcher", resolve)
    actor = SessionContext(
        "grading_run",
        course_id=world.ids["course1"],
        run_id=world.ids["run1"],
    )
    with monkeypatch.context() as patch:
        patch.setenv("DB_ROLE", "rubrica_fetch")
        result = record_citation(first, world.ids["s_alice_a1"], actor)

    snapshot_id = UUID(result["snapshot_id"])
    with world.owner.connect() as db:
        snapshot = db.execute(
            select(WebSnapshot.status, WebSnapshot.text).where(WebSnapshot.id == snapshot_id)
        ).one()
        event = db.execute(
            select(AuditEvent.decision, AuditEvent.reason_code, AuditEvent.args_redacted).where(
                AuditEvent.result_summary["snapshot_id"].astext == str(snapshot_id)
            )
        ).one()
    evidence("proxy_connections", proxy.call_count)
    evidence("snapshot_status", snapshot.status)
    evidence("audit_reason", event.reason_code)
    observed(
        f"{resolve.call_count} lookups, {proxy.call_count} tunnel, {snapshot.status} snapshot."
    )
    assert resolve.call_count == 2 and proxy.call_count == 1
    assert result["status"] == "blocked" and snapshot == ("blocked", None)
    assert (event.decision, event.reason_code) == ("denied", "non_public_address")
    assert event.args_redacted == {
        "url": {"length": len(first), "sha256": sha256(first.encode()).hexdigest()}
    }
