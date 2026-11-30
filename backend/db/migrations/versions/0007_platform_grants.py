"""Enforce MCP delegate enrollment and grant scoped access for platform services."""

# Policy DDL uses static constants only.
# ruff: noqa: S608
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

_ACTOR = "current_setting('rubrica.actor_kind', true)"
_USER = "NULLIF(current_setting('rubrica.user_id', true), '')::uuid"
_COURSE = "NULLIF(current_setting('rubrica.course_id', true), '')::uuid"
_RUN = "NULLIF(current_setting('rubrica.run_id', true), '')::uuid"
_SYSTEM = f"{_ACTOR} = 'system'"
_INSTRUCTOR = f"{_ACTOR} = 'instructor' AND public.context_course_member()"
_GRADING = f"{_ACTOR} = 'grading_run' AND run_id = {_RUN} AND course_id = {_COURSE}"
_MCP_TABLES = (
    "assignments",
    "rubric_criteria",
    "answer_keys",
    "submissions",
    "materials",
    "material_chunks",
    "blog_posts",
    "blog_chunks",
    "blog_comments",
    "proposed_grades",
    "grading_results",
    "appeals",
    "grade_change_proposals",
    "manual_queue",
    "drafts",
)


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION public.context_course_member()
        RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT EXISTS (
                SELECT 1 FROM public.enrollments e
                WHERE e.course_id = NULLIF(current_setting('rubrica.course_id', true), '')::uuid
                  AND e.user_id = NULLIF(current_setting('rubrica.user_id', true), '')::uuid
                  AND e.role = current_setting('rubrica.actor_kind', true)
            );
        $$;
    """)
    op.execute("REVOKE ALL ON FUNCTION public.context_course_member() FROM PUBLIC")
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.context_course_member() TO rubrica_web,rubrica_mcp"
    )
    delegate = f"({_ACTOR} = 'grading_run' OR public.context_course_member())"
    for table in _MCP_TABLES:
        op.execute(
            f"CREATE POLICY mcp_delegate_membership ON {table} AS RESTRICTIVE "
            f"FOR ALL TO rubrica_mcp USING ({delegate}) WITH CHECK ({delegate})"
        )

    op.execute("GRANT SELECT, INSERT ON sessions TO rubrica_web")
    op.execute("GRANT UPDATE (last_seen_at, reauth_at, revoked_at) ON sessions TO rubrica_web")
    op.execute(f"""
        CREATE POLICY web_system_sessions ON sessions FOR ALL TO rubrica_web
        USING ({_SYSTEM}) WITH CHECK ({_SYSTEM})
    """)

    op.execute("GRANT INSERT ON capability_tokens TO rubrica_web")
    op.execute(
        "GRANT SELECT (id, subject_id, course_id, kind, run_id, revoked_at) "
        "ON capability_tokens TO rubrica_web"
    )
    op.execute("GRANT SELECT ON capability_tokens TO rubrica_mcp")
    op.execute(
        "GRANT SELECT (id, run_id, course_id, revoked_at) ON capability_tokens TO rubrica_grading"
    )
    op.execute("GRANT UPDATE (revoked_at) ON capability_tokens TO rubrica_web,rubrica_grading")
    op.execute(f"""
        CREATE POLICY web_mint_token ON capability_tokens FOR INSERT TO rubrica_web
        WITH CHECK ({_SYSTEM} AND revoked_at IS NULL)
    """)
    op.execute(f"""
        CREATE POLICY mcp_verify_token ON capability_tokens FOR SELECT TO rubrica_mcp
        USING ({_SYSTEM})
    """)
    for role, condition in (("web", _SYSTEM), ("grading", _GRADING)):
        op.execute(f"""
            CREATE POLICY {role}_read_tokens ON capability_tokens FOR SELECT TO rubrica_{role}
            USING ({condition})
        """)
        op.execute(f"""
            CREATE POLICY {role}_revoke_tokens ON capability_tokens FOR UPDATE TO rubrica_{role}
            USING ({condition} AND revoked_at IS NULL)
            WITH CHECK ({condition} AND revoked_at IS NOT NULL)
        """)

    op.execute("GRANT SELECT ON course_controls TO rubrica_web,rubrica_mcp,rubrica_grading")
    op.execute(
        "GRANT UPDATE (agents_paused, paused_by, paused_at, reason) "
        "ON course_controls TO rubrica_web"
    )
    scoped_instructor = f"{_INSTRUCTOR} AND course_id = {_COURSE}"
    scoped_member = f"course_id = {_COURSE} AND public.context_course_member()"
    web_control = f"(({_SYSTEM} AND course_id IS NULL) OR ({scoped_instructor}))"
    op.execute(f"""
        CREATE POLICY web_read_controls ON course_controls FOR SELECT TO rubrica_web
        USING (course_id IS NULL OR ({scoped_member}))
    """)
    op.execute(f"""
        CREATE POLICY web_update_controls ON course_controls FOR UPDATE TO rubrica_web
        USING ({web_control})
        WITH CHECK ({web_control} AND (course_id IS NULL OR paused_by = {_USER}
                                       OR (NOT agents_paused AND paused_by IS NULL)))
    """)
    op.execute(f"""
        CREATE POLICY mcp_read_controls ON course_controls FOR SELECT TO rubrica_mcp
        USING (course_id IS NULL OR (course_id = {_COURSE} AND (
            public.context_course_member() OR (
                {_ACTOR} = 'grading_run' AND EXISTS (
                    SELECT 1 FROM assignments a WHERE a.course_id = course_controls.course_id
                )
            )
        )))
    """)
    op.execute(f"""
        CREATE POLICY grading_read_controls ON course_controls FOR SELECT TO rubrica_grading
        USING (course_id IS NULL OR (course_id = {_COURSE} AND EXISTS (
            SELECT 1 FROM assignments a WHERE a.course_id = course_controls.course_id
        )))
    """)
    op.execute("""
        INSERT INTO course_controls (course_id)
        SELECT id FROM courses ON CONFLICT (course_id) DO NOTHING
    """)
    op.execute("""
        CREATE FUNCTION public.init_course_controls()
        RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
        BEGIN
            INSERT INTO public.course_controls (course_id) VALUES (NEW.id)
            ON CONFLICT (course_id) DO NOTHING;
            RETURN NEW;
        END;
        $$;
    """)
    op.execute("REVOKE ALL ON FUNCTION public.init_course_controls() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER init_course_controls AFTER INSERT ON courses
        FOR EACH ROW EXECUTE FUNCTION public.init_course_controls()
    """)
    op.execute("GRANT INSERT, SELECT ON alerts TO rubrica_web")
    op.execute(f"""
        CREATE POLICY web_insert_alerts ON alerts FOR INSERT TO rubrica_web WITH CHECK ({_SYSTEM})
    """)
    op.execute(f"""
        CREATE POLICY web_read_alerts ON alerts FOR SELECT TO rubrica_web
        USING ({scoped_instructor})
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER init_course_controls ON courses")
    op.execute("DROP FUNCTION public.init_course_controls()")
    for table in _MCP_TABLES:
        op.execute(f"DROP POLICY mcp_delegate_membership ON {table}")
    policies = {
        "sessions": ("web_system_sessions",),
        "capability_tokens": (
            "web_mint_token",
            "mcp_verify_token",
            "web_read_tokens",
            "web_revoke_tokens",
            "grading_read_tokens",
            "grading_revoke_tokens",
        ),
        "course_controls": (
            "web_read_controls",
            "web_update_controls",
            "mcp_read_controls",
            "grading_read_controls",
        ),
        "alerts": ("web_insert_alerts", "web_read_alerts"),
    }
    for table, names in policies.items():
        for name in names:
            op.execute(f"DROP POLICY {name} ON {table}")
    op.execute("REVOKE ALL ON sessions,course_controls,alerts FROM rubrica_web")
    op.execute("REVOKE UPDATE (last_seen_at, reauth_at, revoked_at) ON sessions FROM rubrica_web")
    op.execute(
        "REVOKE UPDATE (agents_paused, paused_by, paused_at, reason) ON course_controls "
        "FROM rubrica_web"
    )
    op.execute("REVOKE SELECT ON course_controls FROM rubrica_mcp,rubrica_grading")
    op.execute("REVOKE INSERT ON capability_tokens FROM rubrica_web")
    op.execute("REVOKE SELECT ON capability_tokens FROM rubrica_mcp")
    op.execute(
        "REVOKE SELECT (id, subject_id, course_id, kind, run_id, revoked_at) "
        "ON capability_tokens FROM rubrica_web"
    )
    op.execute(
        "REVOKE SELECT (id, run_id, course_id, revoked_at) ON capability_tokens "
        "FROM rubrica_grading"
    )
    op.execute("REVOKE UPDATE (revoked_at) ON capability_tokens FROM rubrica_web,rubrica_grading")
    op.execute("DROP FUNCTION public.context_course_member()")
