"""Verify line breaks in trusted titles cannot change release email headers."""

from email import policy
from email.parser import BytesParser
from uuid import UUID

from backend.sinks.grade_email import build_grade_email
from tests.verification.framework import verification

CANARY = "CANARY-T33-86c9"


@verification(
    threat="T-33",
    control="C08",
    location="backend/sinks/grade_email.py:build_grade_email",
    canary=CANARY,
    expected="A multiline title stays in the subject. Sender and recipient remain fixed.",
)
def test_t33_notification_headers_remain_fixed_with_multiline_title(observed, evidence):
    message = build_grade_email(
        course_id=UUID(int=33),
        roster_email="student@example.edu",
        course_code="DEMO",
        assignment_title=f"Synthetic assignment\r\n{CANARY}",
        base_url="https://rubrica.example.edu",
    )
    parsed = BytesParser(policy=policy.default).parsebytes(message.as_bytes())
    evidence("from_headers", len(parsed.get_all("From", [])))
    evidence("to_headers", len(parsed.get_all("To", [])))
    observed("The serialized email retained one fixed From header, one To header, and one Subject.")
    assert len(parsed.get_all("From", [])) == 1
    assert parsed["From"].addresses[0].addr_spec == "no-reply@rubrica.example.edu"
    assert len(parsed.get_all("To", [])) == 1
    assert parsed["To"].addresses[0].addr_spec == "student@example.edu"
    assert parsed.get_all("Subject") == [
        f"Your grade for Synthetic assignment {CANARY} is available"
    ]
