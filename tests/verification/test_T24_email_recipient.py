"""Verify the notification sink sends only to the supplied roster address."""

from unittest.mock import MagicMock
from uuid import UUID

import pytest

from backend.sinks import grade_email
from tests.verification.framework import verification

CANARY = "CANARY-T24-aa24"


@verification(
    threat="T-24",
    control="C08",
    location="backend/sinks/grade_email.py:build_grade_email; "
    "backend/sinks/grade_email.py:send_grade_email",
    canary=CANARY,
    expected="The grade notification uses one roster address and the Mailpit SMTP host.",
)
def test_t24_release_notification_uses_only_the_roster_address(monkeypatch, observed, evidence):
    args = {
        "roster_email": "synthetic-student@example.edu",
        "assignment_title": "Synthetic grade",
        "course_code": "DEMO",
        "base_url": "https://rubrica.example.edu",
        "course_id": UUID(int=24),
    }
    with pytest.raises(TypeError, match="recipient"):
        grade_email.build_grade_email(**args, recipient=f"{CANARY}@example.edu")
    message = grade_email.build_grade_email(**args)
    smtp = MagicMock()
    monkeypatch.setattr(grade_email, "SMTP", smtp)

    with pytest.raises(ValueError, match="require Mailpit"):
        grade_email.send_grade_email(message, smtp_host="example.edu")
    grade_email.send_grade_email(message, smtp_host="mailpit")
    addresses = [entry.addr_spec for entry in message["To"].addresses]

    smtp.assert_called_once_with("mailpit", 1025, timeout=10)
    smtp.return_value.__enter__.return_value.send_message.assert_called_once_with(message)
    evidence("recipient_count", len(addresses))
    evidence("smtp_host", smtp.call_args.args[0])
    observed("The SMTP boundary received one message with one roster recipient.")
    assert addresses == [args["roster_email"]]
    assert message["Cc"] is None and message["Bcc"] is None
    assert CANARY not in message.as_string()
