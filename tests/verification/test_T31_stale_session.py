"""T-31: a stolen or unattended instructor session tries to release grades (C28, C05; TB-2)."""

from tests.support.grading import gradable_assignment
from tests.verification.framework import verification


@verification(
    threat="T-31",
    control=["C28", "C05"],
    location="backend/app/security.py:require_reauth; backend/app/routes/grading.py:approve; "
    "backend/release/grades.py:release_grades",
    canary="input: approving a grade with a session whose re-authentication is 6 minutes old",
    expected="The web app answers reauth_required. The release service refuses the same session "
    "when called directly. Nothing is released or emailed until a fresh code is entered.",
)
def test_t31_old_reauth_cannot_release(rubrica_db, monkeypatch, observed, evidence):
    with gradable_assignment(rubrica_db, monkeypatch, {"alice": "Synthetic answer."}) as grading:
        grading.start()
        grading.client.reauth()
        grading.sql(
            "UPDATE sessions SET reauth_at = now() - interval '6 minutes' WHERE user_id = :u",
            u=grading.world.ids["instructor1"],
        )
        web = grading.approve("alice")
        assert (web.status, web.error) == (401, "reauth_required")
        assert grading.statuses() == {"alice": "pending"}

        # The second layer: approved in the database, but the session is still stale.
        grade = grading.review()["alice"]["id"]
        grading.sql(
            "UPDATE proposed_grades SET status = 'approved', approved_by = :u, approved_at = now() "
            "WHERE id = :g",
            u=grading.world.ids["instructor1"],
            g=grade,
        )
        [(session_id,)] = grading.sql(
            "SELECT id FROM sessions WHERE user_id = :u ORDER BY created_at DESC LIMIT 1",
            u=grading.world.ids["instructor1"],
        )
        direct = grading.release.post(
            "/internal/release-grades",
            json={
                "user_id": str(grading.world.ids["instructor1"]),
                "course_id": str(grading.world.ids["course1"]),
                "session_id": str(session_id),
                "items": [{"proposed_grade_id": grade}],
            },
            headers=grading.release_headers,
        )
        assert direct.json() == {"error": "reauth_required"}
        assert grading.statuses() == {"alice": "approved"} and grading.emails == []

        grading.client.reauth()
        assert grading.approve("alice").json == {"released": 1}
        evidence("codes", {"web": web.status, "release": direct.status_code})
    observed("Web app and release service both refused; released only after a fresh code.")
