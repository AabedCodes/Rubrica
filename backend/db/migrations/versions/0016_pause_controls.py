"""Pause and kill switch (E10; C30, C31).

- Only the operator's kill switch (backend/identity/kill_switch.py, run as the owner) changes
  the global row. 0007 let rubrica_web change it, so a compromised web app could have turned
  the kill switch off.
- The grading harness queues what a run leaves behind itself. A pause revokes the run token,
  so the MCP server can't do it.

Revision ID: 0016
Revises: 0015
"""

# DDL interpolates only static SQL fragments defined in this revision.
# ruff: noqa: S608
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

_ACTOR = "current_setting('rubrica.actor_kind', true)"
_USER = "NULLIF(current_setting('rubrica.user_id', true), '')::uuid"
_COURSE = "NULLIF(current_setting('rubrica.course_id', true), '')::uuid"
_OWN_COURSE = (
    f"({_ACTOR} = 'instructor' AND public.context_course_member() AND course_id = {_COURSE})"
)
_GLOBAL = f"({_ACTOR} = 'system' AND course_id IS NULL)"


def _update_policy(who: str, check: str) -> None:
    op.execute("DROP POLICY web_update_controls ON course_controls")
    op.execute(f"""
        CREATE POLICY web_update_controls ON course_controls FOR UPDATE TO rubrica_web
        USING ({who}) WITH CHECK (({who}) AND ({check}))
    """)


def upgrade() -> None:
    by_caller = f"paused_by = {_USER} OR (NOT agents_paused AND paused_by IS NULL)"
    _update_policy(_OWN_COURSE, by_caller)
    # Of `wanted`, the run's submissions that still need a grade go to the manual queue.
    op.execute(f"""
        CREATE FUNCTION public.queue_run_leftovers(wanted uuid[], reason text)
        RETURNS SETOF uuid LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
            INSERT INTO public.manual_queue (id, submission_id, reason_code)
            SELECT gen_random_uuid(), u.id, reason
            FROM public.run_ungraded_submissions() AS u(id)
            WHERE u.id = ANY(wanted) AND {_ACTOR} = 'grading_run'
            RETURNING submission_id;
        $$;
    """)
    op.execute("REVOKE ALL ON FUNCTION public.queue_run_leftovers(uuid[], text) FROM PUBLIC")
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.queue_run_leftovers(uuid[], text) TO rubrica_grading"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION public.queue_run_leftovers(uuid[], text)")
    _update_policy(
        f"{_GLOBAL} OR {_OWN_COURSE}",
        f"course_id IS NULL OR paused_by = {_USER} OR (NOT agents_paused AND paused_by IS NULL)",
    )
