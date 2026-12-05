"""Verify the fixed grade-release email has only the application link."""

from uuid import UUID

import pytest

from backend.sinks.grade_email import build_grade_email
from tests.verification.framework import verification

CANARY = "CANARY-T11-c811"


@verification(
    threat="T-11",
    control="C08",
    location="backend/sinks/grade_email.py:build_grade_email",
    canary=CANARY,
    expected="The builder excludes generated feedback and includes one application link.",
)
def test_t11_release_email_link_comes_from_application_configuration(observed, evidence):
    course = UUID(int=11)
    args = {
        "course_id": course,
        "assignment_title": "Synthetic rubric",
        "course_code": "DEMO",
        "roster_email": "student@example.edu",
        "base_url": "https://rubrica.example.edu",
    }
    with pytest.raises(TypeError, match="feedback"):
        build_grade_email(**args, feedback=f"https://example.edu/{CANARY}")
    message = build_grade_email(**args)
    body = message.get_content()
    links = [word for word in body.split() if word.startswith(("https://", "http://"))]

    evidence("links", len(links))
    evidence("feedback_marker_present", CANARY in body)
    observed(f"Only {len(links)} link was generated, using the application base URL.")
    assert links == [f"https://rubrica.example.edu/courses/{course}/grades"]
    assert CANARY not in body
