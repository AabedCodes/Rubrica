"""Grading-run limits (C30). Starting values: record the final ones in the report (§6).

The orchestrator makes one tool call per step: list once, then per submission grade
plus store-or-queue, then a final answer. STEPS_PER_SUBMISSION leaves one spare step each.
"""

from backend.agents.common.loop import Limits

BASE_STEPS = 3  # list_run_submissions, final answer, one spare
STEPS_PER_SUBMISSION = 3  # grade_submission, store/queue, one spare
MAX_RUN_SECONDS = 30 * 60.0  # inside GRADING_MAX_TTL (4 h) for the run token
ORCHESTRATOR_MAX_OUTPUT_TOKENS = 500
GRADER_MAX_OUTPUT_TOKENS = 2000
CHECKER_MAX_OUTPUT_TOKENS = 100
ATTEMPTS = 2  # C19: two independent grader calls per submission
DISAGREEMENT_POINTS = 1  # same threshold as C2's store_proposed_grade flag (§7)
MCP_TOOLS = frozenset({"list_run_submissions", "store_proposed_grade", "send_to_manual_queue"})


def limits_for(submission_count: int) -> Limits:
    return Limits(
        max_steps=BASE_STEPS + STEPS_PER_SUBMISSION * submission_count,
        max_seconds=MAX_RUN_SECONDS,
        max_output_tokens=ORCHESTRATOR_MAX_OUTPUT_TOKENS,
    )
