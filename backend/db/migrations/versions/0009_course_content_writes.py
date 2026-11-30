"""Allow scoped web writes for draft assignments and material ingestion jobs."""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT INSERT ON assignments,jobs TO rubrica_web")
    op.execute("GRANT SELECT ON materials TO rubrica_web")
    op.execute("""
        CREATE POLICY web_insert_assignment ON assignments FOR INSERT TO rubrica_web
        WITH CHECK (
            current_setting('rubrica.actor_kind', true) = 'instructor'
            AND public.context_course_member()
            AND course_id = NULLIF(current_setting('rubrica.course_id', true), '')::uuid
            AND created_by = NULLIF(current_setting('rubrica.user_id', true), '')::uuid
            AND status = 'draft'
        )
    """)
    op.execute("""
        CREATE POLICY web_read_material ON materials FOR SELECT TO rubrica_web
        USING (
            current_setting('rubrica.actor_kind', true) = 'instructor'
            AND public.context_course_member()
            AND course_id = NULLIF(current_setting('rubrica.course_id', true), '')::uuid
        )
    """)
    op.execute("""
        CREATE POLICY web_queue_material ON jobs FOR INSERT TO rubrica_web
        WITH CHECK (
            kind = 'parse_material' AND status = 'queued' AND attempts = 0 AND locked_at IS NULL
            AND current_setting('rubrica.actor_kind', true) = 'instructor'
            AND public.context_course_member()
            AND payload ->> 'content_type' = 'application/pdf'
            AND payload ->> 'upload_id' = payload ->> 'material_id'
            AND EXISTS (
                SELECT 1 FROM materials m
                WHERE m.id::text = jobs.payload ->> 'material_id'
                  AND m.course_id::text = jobs.payload ->> 'course_id'
                  AND m.uploader_id = NULLIF(current_setting('rubrica.user_id', true), '')::uuid
                  AND m.status = 'pending'
            )
        )
    """)


def downgrade() -> None:
    op.execute("DROP POLICY web_queue_material ON jobs")
    op.execute("DROP POLICY web_read_material ON materials")
    op.execute("DROP POLICY web_insert_assignment ON assignments")
    op.execute("REVOKE SELECT ON materials FROM rubrica_web")
    op.execute("REVOKE INSERT ON assignments,jobs FROM rubrica_web")
