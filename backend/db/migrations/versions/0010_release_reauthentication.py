"""Give the release service a scoped proof of recent instructor re-authentication."""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION public.release_session_is_fresh(wanted_session uuid)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT EXISTS (
                SELECT 1
                FROM public.sessions s
                JOIN public.enrollments e ON e.user_id = s.user_id
                WHERE s.id = wanted_session AND s.revoked_at IS NULL
                  AND s.reauth_at BETWEEN clock_timestamp() - interval '5 minutes'
                                      AND clock_timestamp()
                  AND s.last_seen_at >= clock_timestamp() - interval '30 minutes'
                  AND e.role = 'instructor'
                  AND current_setting('rubrica.actor_kind', true) = 'instructor'
                  AND s.user_id = NULLIF(current_setting('rubrica.user_id', true), '')::uuid
                  AND e.course_id = NULLIF(current_setting('rubrica.course_id', true), '')::uuid
                FOR SHARE OF s, e
            );
        $$;
    """)
    op.execute("REVOKE ALL ON FUNCTION public.release_session_is_fresh(uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.release_session_is_fresh(uuid) TO rubrica_release")
    op.execute("""
        CREATE FUNCTION public.release_assignment_has_rubric(wanted_assignment uuid)
        RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT EXISTS (
                SELECT 1 FROM public.rubric_criteria r
                JOIN public.assignments a ON a.id = r.assignment_id
                WHERE a.id = wanted_assignment
                  AND current_setting('rubrica.actor_kind', true) = 'instructor'
                  AND a.course_id = NULLIF(current_setting('rubrica.course_id', true), '')::uuid
            );
        $$;
    """)
    op.execute("REVOKE ALL ON FUNCTION public.release_assignment_has_rubric(uuid) FROM PUBLIC")
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.release_assignment_has_rubric(uuid) TO rubrica_release"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION public.release_assignment_has_rubric(uuid)")
    op.execute("DROP FUNCTION public.release_session_is_fresh(uuid)")
