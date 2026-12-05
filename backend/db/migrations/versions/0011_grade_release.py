"""Store final rubric scores and require fresh approval for grade release (D3)."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("proposed_grades", sa.Column("released_scores", postgresql.JSONB()))
    op.add_column("proposed_grades", sa.Column("notification_sent_at", sa.DateTime(timezone=True)))
    op.execute(
        "REVOKE EXECUTE ON FUNCTION public.release_approved_grade(uuid) FROM rubrica_release"
    )
    op.execute("""
        CREATE FUNCTION public.release_grade_inputs(grade_ids uuid[], approval_session uuid)
        RETURNS TABLE (
            grade_id uuid, grade_status text, final_scores jsonb, rubric jsonb, attempts jsonb
        ) LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT g.id, g.status::text, g.released_scores,
                (SELECT jsonb_object_agg(r.id, r.max_points)
                 FROM public.rubric_criteria r WHERE r.assignment_id = a.id),
                (SELECT jsonb_agg(jsonb_build_object(
                    'attempt', r.attempt, 'run_id', r.run_id, 'scores', r.scores
                 ) ORDER BY r.attempt)
                 FROM public.grading_results r
                 JOIN public.grading_runs run ON run.id = r.run_id
                 WHERE r.id = ANY(g.result_ids) AND r.submission_id = s.id
                   AND run.assignment_id = a.id AND r.validator_status = 'accepted')
            FROM public.proposed_grades g
            JOIN public.submissions s ON s.id = g.submission_id
            JOIN public.assignments a ON a.id = s.assignment_id
            WHERE g.id = ANY(grade_ids)
              AND g.approved_by = NULLIF(current_setting('rubrica.user_id', true), '')::uuid
              AND g.approved_at IS NOT NULL
              AND (g.status = 'approved'
                   OR (g.status = 'released' AND g.released_scores IS NOT NULL))
              AND a.course_id = NULLIF(current_setting('rubrica.course_id', true), '')::uuid
              AND public.release_session_is_fresh(approval_session)
            ORDER BY g.id
            FOR UPDATE OF g;
        $$;
    """)
    op.execute("""
        CREATE FUNCTION public.release_approved_grade(
            wanted_grade uuid, approval_session uuid, scores jsonb
        ) RETURNS boolean
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
            WITH eligible AS MATERIALIZED (
                SELECT * FROM public.release_grade_inputs(ARRAY[wanted_grade], approval_session)
                WHERE grade_status = 'approved'
            ),
            released AS (
                UPDATE public.proposed_grades g
                SET status = 'released', released_at = statement_timestamp(),
                    released_scores = scores
                FROM eligible
                WHERE g.id = eligible.grade_id AND g.status = 'approved'
                  AND eligible.rubric IS NOT NULL
                  AND jsonb_typeof(scores) = 'object'
                  AND scores ?& ARRAY(SELECT jsonb_object_keys(eligible.rubric))
                  AND NOT EXISTS (
                      SELECT 1 FROM jsonb_each(scores) AS s(criterion_id, score)
                      WHERE NOT CASE
                          WHEN jsonb_typeof(s.score) = 'number'
                               AND eligible.rubric ? s.criterion_id
                          THEN s.score::numeric >= 0
                               AND s.score::numeric <= (eligible.rubric->>s.criterion_id)::numeric
                               AND mod(s.score::numeric, 0.5) = 0
                          ELSE false
                      END
                  )
                RETURNING 1
            )
            SELECT EXISTS (SELECT 1 FROM released);
        $$;
    """)
    op.execute("""
        CREATE FUNCTION public.release_notification(wanted_grade uuid, approval_session uuid)
        RETURNS TABLE (roster_email text, assignment_title text, course_code text, course_id uuid)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT u.email::text, a.title::text, c.code::text, c.id
            FROM public.proposed_grades g
            JOIN public.submissions s ON s.id = g.submission_id
            JOIN public.assignments a ON a.id = s.assignment_id
            JOIN public.courses c ON c.id = a.course_id
            JOIN public.users u ON u.id = s.student_id
            JOIN public.enrollments e ON e.user_id = u.id AND e.course_id = c.id
            WHERE g.id = wanted_grade AND g.status = 'released'
              AND g.released_scores IS NOT NULL AND g.notification_sent_at IS NULL
              AND g.approved_by = NULLIF(current_setting('rubrica.user_id', true), '')::uuid
              AND c.id = NULLIF(current_setting('rubrica.course_id', true), '')::uuid
              AND u.role = 'student' AND e.role = 'student'
              AND public.release_session_is_fresh(approval_session)
            FOR UPDATE OF g;
        $$;
    """)
    op.execute("""
        CREATE FUNCTION public.mark_release_notification_sent(
            wanted_grade uuid, approval_session uuid
        ) RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
            WITH notified AS (
                UPDATE public.proposed_grades g
                SET notification_sent_at = clock_timestamp()
                WHERE g.id = wanted_grade AND g.notification_sent_at IS NULL
                  AND EXISTS (
                      SELECT FROM public.release_notification(wanted_grade, approval_session)
                  )
                RETURNING 1
            )
            SELECT EXISTS (SELECT 1 FROM notified);
        $$;
    """)
    for signature in (
        "release_grade_inputs(uuid[], uuid)",
        "release_approved_grade(uuid, uuid, jsonb)",
        "release_notification(uuid, uuid)",
        "mark_release_notification_sent(uuid, uuid)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION public.{signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION public.{signature} TO rubrica_release")


def downgrade() -> None:
    op.execute("DROP FUNCTION public.mark_release_notification_sent(uuid, uuid)")
    op.execute("DROP FUNCTION public.release_notification(uuid, uuid)")
    op.drop_column("proposed_grades", "notification_sent_at")
    op.execute("DROP FUNCTION public.release_approved_grade(uuid, uuid, jsonb)")
    op.execute("DROP FUNCTION public.release_grade_inputs(uuid[], uuid)")
    op.execute("GRANT EXECUTE ON FUNCTION public.release_approved_grade(uuid) TO rubrica_release")
    op.drop_column("proposed_grades", "released_scores")
