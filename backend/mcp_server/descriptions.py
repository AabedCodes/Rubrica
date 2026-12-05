"""Tool descriptions shown to agents (C17: snapshot-tested; changes need C and B review).

Descriptions are part of what a model reads, so they're pinned like code: the snapshot test
(tests/unit/test_mcp_tool_snapshot.py) fails on any change that isn't in the snapshot file.
"""

DESCRIPTIONS: dict[str, str] = {
    "list_run_submissions": (
        "List the IDs of the submissions in this grading run. Takes no arguments. "
        "Returns {submission_ids: [uuid, ...]}."
    ),
    "store_proposed_grade": (
        "Store a pending proposed grade for one submission from its two validated grading "
        "results. Pass the two result IDs that grade_submission returned (attempts 1 and 2). "
        "The score is taken from the stored results; it cannot be set here. "
        "Returns {proposed_grade_id: uuid}."
    ),
    "send_to_manual_queue": (
        "Send a submission to the instructor's manual grading queue instead of proposing a "
        "grade. reason_code is one of: validator_rejected, step_limit, budget_exceeded, "
        "grader_error, paused. Returns {queue_id: uuid}."
    ),
}
