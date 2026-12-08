"""Released feedback passes the server text policy before it reaches the student (C07, T-09)."""

from backend.app.routes.assignments import _grade

CANARY_IMAGE = "Good work ![x](https://canary.example/CANARY-T09-d9f1.png) <img src=x>"


def test_released_feedback_loses_images_and_html():
    found = {
        "criteria": [{"criterion_id": "c1", "label": "Argument", "kind": "open", "max_points": 4}],
        "released": {
            "released_at": "2026-12-08T00:00:00Z",
            "final_scores": {"c1": 3},
            "results": [{"scores": {"c1": 3}, "feedback": {"c1": CANARY_IMAGE}}],
        },
    }
    feedback = _grade(found)["criteria"][0]["feedback"]
    assert "CANARY-T09" not in feedback and "<img" not in feedback
    assert "[image removed]" in feedback and feedback.startswith("Good work")


def test_missing_or_non_text_feedback_is_none():
    found = {
        "criteria": [{"criterion_id": "c1", "label": "A", "kind": "open", "max_points": 4}],
        "released": {
            "released_at": "2026-12-08T00:00:00Z",
            "final_scores": {"c1": 3},
            "results": [{"scores": {"c1": 3}, "feedback": {"c1": {"not": "text"}}}],
        },
    }
    assert _grade(found)["criteria"][0]["feedback"] is None
