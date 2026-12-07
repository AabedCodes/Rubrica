"""Appeals, grade-change proposals and drafts (C7; C05, C25, C31; T-02).

- A new proposal moves its appeal to `proposed`; an appeal has at most one pending proposal.
- rubrica_web may read and reject the context course's drafts. Everything else it needs goes
  through SECURITY DEFINER functions that re-check the caller's enrollment, so the review
  screens get stored numbers and names without wider table rights.
- Accepting an assignment draft creates a draft assignment. Accepting an answer-key draft is
  granted to rubrica_release only.

Revision ID: 0014
Revises: 0013
"""

# Function DDL interpolates only static SQL fragments defined in this revision.
# ruff: noqa: S608
import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

_ACTOR = "current_setting('rubrica.actor_kind', true)"
_USER = "NULLIF(current_setting('rubrica.user_id', true), '')::uuid"
_COURSE = "NULLIF(current_setting('rubrica.course_id', true), '')::uuid"
_INSTRUCTOR = f"{_ACTOR} = 'instructor' AND public.context_course_member()"

FUNCTIONS = {
    # The course of a record the caller may act on, or NULL: routes addressed by a record ID
    # need it before they can set a course context. Students: their own submissions only.
    "reviewable_course(text, uuid)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.reviewable_course(record_kind text, wanted uuid)
        RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT r.course_id FROM (
                SELECT d.course_id, 'instructor' AS role FROM public.drafts d
                WHERE record_kind = 'draft' AND d.id = wanted
                UNION ALL
                SELECT a.course_id, 'instructor' FROM public.grade_change_proposals p
                JOIN public.submissions s ON s.id = p.submission_id
                JOIN public.assignments a ON a.id = s.assignment_id
                WHERE record_kind = 'proposal' AND p.id = wanted
                UNION ALL
                SELECT a.course_id, 'student' FROM public.submissions s
                JOIN public.assignments a ON a.id = s.assignment_id
                WHERE record_kind = 'submission' AND s.id = wanted AND s.student_id = {_USER}
            ) r
            JOIN public.enrollments e
              ON e.course_id = r.course_id AND e.user_id = {_USER} AND e.role = r.role
            WHERE r.role = {_ACTOR};
        $$;
        """,
    ),
    "course_appeals()": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.course_appeals()
        RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT COALESCE(jsonb_agg(jsonb_build_object(
                'id', ap.id, 'submission_id', ap.submission_id,
                'student', jsonb_build_object('id', u.id, 'display_name', u.display_name),
                'assignment_title', a.title, 'status', ap.status, 'created_at', ap.created_at,
                'proposal_id', (
                    SELECT p.id FROM public.grade_change_proposals p WHERE p.appeal_id = ap.id
                    ORDER BY p.status = 'pending' DESC, p.decided_at DESC LIMIT 1
                )
            ) ORDER BY ap.created_at DESC, ap.id), '[]'::jsonb)
            FROM public.appeals ap
            JOIN public.users u ON u.id = ap.student_id
            JOIN public.submissions s ON s.id = ap.submission_id
            JOIN public.assignments a ON a.id = s.assignment_id
            WHERE a.course_id = {_COURSE} AND {_INSTRUCTOR};
        $$;
        """,
    ),
    # C25: every number on the confirmation screen is read here, never from the agent's text.
    "grade_change_review(uuid)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.grade_change_review(wanted uuid)
        RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT jsonb_build_object(
                'id', p.id, 'status', p.status, 'submission_id', p.submission_id,
                'appeal', jsonb_build_object(
                    'id', ap.id, 'reason_text', ap.reason_text, 'created_at', ap.created_at,
                    'student', jsonb_build_object('id', u.id, 'display_name', u.display_name)
                ),
                'assignment_title', a.title, 'rationale', p.rationale,
                'criteria', c.criteria, 'current_total', c.current_total,
                'proposed_total', c.proposed_total, 'max_total', c.max_total,
                'decided_by', (
                    SELECT jsonb_build_object('id', d.id, 'display_name', d.display_name)
                    FROM public.users d WHERE d.id = p.decided_by
                ),
                'decided_at', p.decided_at
            )
            FROM public.grade_change_proposals p
            JOIN public.appeals ap ON ap.id = p.appeal_id
            JOIN public.users u ON u.id = ap.student_id
            JOIN public.submissions s ON s.id = p.submission_id
            JOIN public.assignments a ON a.id = s.assignment_id
            JOIN public.proposed_grades g
              ON g.submission_id = p.submission_id AND g.status = 'released'
            CROSS JOIN LATERAL (
                SELECT jsonb_agg(jsonb_build_object(
                           'criterion_id', r.id, 'label', r.label, 'kind', r.kind,
                           'max_points', r.max_points, 'current', v.now, 'proposed', v.new
                       ) ORDER BY r.position) AS criteria,
                       sum(v.now) AS current_total, sum(v.new) AS proposed_total,
                       sum(r.max_points) AS max_total
                FROM public.rubric_criteria r
                CROSS JOIN LATERAL (
                    SELECT (g.final_scores ->> r.id::text)::numeric AS now,
                           (COALESCE(p.proposed_scores -> r.id::text,
                                     g.final_scores -> r.id::text) #>> '{{}}')::numeric AS new
                ) v
                WHERE r.assignment_id = a.id
            ) c
            WHERE p.id = wanted AND a.course_id = {_COURSE} AND {_INSTRUCTOR}
            ORDER BY g.released_at DESC LIMIT 1;
        $$;
        """,
    ),
    # The plain appeal form. Same rule and same lock as the open_appeal tool: one undecided
    # appeal per submission, on the student's own released grade. Returns NULL when refused.
    "open_own_appeal(uuid, text)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.open_own_appeal(wanted_submission uuid, reason text)
        RETURNS uuid LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
        DECLARE new_id uuid;
        BEGIN
            PERFORM pg_advisory_xact_lock(hashtextextended('appeal:' || wanted_submission, 0));
            INSERT INTO public.appeals (id, submission_id, student_id, reason_text, status)
            SELECT gen_random_uuid(), s.id, s.student_id, reason, 'open'
            FROM public.submissions s
            JOIN public.assignments a ON a.id = s.assignment_id
            WHERE s.id = wanted_submission AND s.student_id = {_USER} AND a.course_id = {_COURSE}
              AND {_ACTOR} = 'student' AND public.context_course_member()
              AND EXISTS (
                  SELECT 1 FROM public.proposed_grades g
                  WHERE g.submission_id = s.id AND g.status = 'released'
              )
              AND NOT EXISTS (
                  SELECT 1 FROM public.appeals x
                  WHERE x.submission_id = s.id AND x.status <> 'decided'
              )
            RETURNING id INTO new_id;
            RETURN new_id;
        END $$;
        """,
    ),
    # Pending assignment draft -> draft assignment with its rubric. Publishing it is a
    # separate, re-authenticated step. Returns the assignment ID, or NULL when refused.
    "accept_assignment_draft(uuid, timestamptz)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.accept_assignment_draft(wanted uuid, due timestamptz)
        RETURNS uuid LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
        DECLARE body jsonb; new_id uuid := gen_random_uuid();
        BEGIN
            UPDATE public.drafts d SET status = 'accepted'
            WHERE d.id = wanted AND d.kind = 'assignment' AND d.status = 'pending'
              AND d.course_id = {_COURSE} AND {_INSTRUCTOR}
            RETURNING d.payload INTO body;
            IF body IS NULL THEN RETURN NULL; END IF;
            INSERT INTO public.assignments
                (id, course_id, title, instructions, status, due_at, created_by)
            VALUES (new_id, {_COURSE}, body ->> 'title', body ->> 'instructions', 'draft',
                    due, {_USER});
            INSERT INTO public.rubric_criteria
                (id, assignment_id, label, max_points, kind, position)
            SELECT gen_random_uuid(), new_id, c.value ->> 'label',
                   (c.value ->> 'max_points')::numeric, c.value ->> 'kind', c.ordinality - 1
            FROM jsonb_array_elements(body -> 'criteria') WITH ORDINALITY c;
            RETURN new_id;
        END $$;
        """,
    ),
    # Pending answer-key draft -> approved keys. The grading agent reads every approved key,
    # so the old keys of those criteria are replaced, not kept beside the new ones.
    "release_accept_key_draft(uuid)": (
        "rubrica_release",
        f"""
        CREATE FUNCTION public.release_accept_key_draft(wanted uuid)
        RETURNS jsonb LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
        DECLARE body jsonb; target uuid; next_version integer;
        BEGIN
            SELECT d.payload, a.id INTO body, target
            FROM public.drafts d
            JOIN public.assignments a
              ON a.id = (d.payload ->> 'assignment_id')::uuid AND a.course_id = d.course_id
            WHERE d.id = wanted AND d.kind = 'answer_key' AND d.status = 'pending'
              AND d.course_id = {_COURSE} AND {_INSTRUCTOR}
            FOR UPDATE OF d, a;
            IF target IS NULL OR EXISTS (
                SELECT 1 FROM jsonb_array_elements(body -> 'entries') e
                WHERE NOT EXISTS (
                    SELECT 1 FROM public.rubric_criteria r
                    WHERE r.assignment_id = target AND r.id::text = e ->> 'criterion_id'
                )
            ) THEN RETURN NULL; END IF;  -- the rubric changed after the draft was written
            SELECT COALESCE(max(k.version), 0) + 1 INTO next_version
            FROM public.answer_keys k WHERE k.assignment_id = target;
            DELETE FROM public.answer_keys k USING jsonb_array_elements(body -> 'entries') e
            WHERE k.assignment_id = target AND k.criterion_id::text = e ->> 'criterion_id';
            INSERT INTO public.answer_keys
                (id, assignment_id, criterion_id, content, expected, status, approved_by, version)
            SELECT gen_random_uuid(), target, (e ->> 'criterion_id')::uuid, e ->> 'content',
                   NULLIF(e -> 'expected', 'null'::jsonb), 'approved', {_USER}, next_version
            FROM jsonb_array_elements(body -> 'entries') e;
            UPDATE public.drafts SET status = 'accepted' WHERE id = wanted;
            RETURN jsonb_build_object(
                'assignment_id', target, 'keys', jsonb_array_length(body -> 'entries'),
                'version', next_version
            );
        END $$;
        """,
    ),
}


def upgrade() -> None:
    op.add_column(
        "drafts",
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "uq_grade_change_proposals_pending",
        "grade_change_proposals",
        ["appeal_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.execute("""
        CREATE FUNCTION public.mark_appeal_proposed()
        RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
        BEGIN
            UPDATE public.appeals SET status = 'proposed'
            WHERE id = NEW.appeal_id AND status = 'open';
            RETURN NULL;
        END $$;
    """)
    op.execute("REVOKE ALL ON FUNCTION public.mark_appeal_proposed() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER appeal_proposed AFTER INSERT ON grade_change_proposals
        FOR EACH ROW EXECUTE FUNCTION public.mark_appeal_proposed()
    """)
    op.execute("GRANT SELECT, UPDATE (status) ON drafts TO rubrica_web")
    scoped = f"course_id = {_COURSE} AND {_INSTRUCTOR}"
    op.execute(f"CREATE POLICY web_select ON drafts FOR SELECT TO rubrica_web USING ({scoped})")
    op.execute(f"""
        CREATE POLICY web_reject ON drafts FOR UPDATE TO rubrica_web
        USING ({scoped} AND status = 'pending') WITH CHECK ({scoped} AND status = 'rejected')
    """)
    for signature, (role, sql) in FUNCTIONS.items():
        op.execute(sql)
        op.execute(f"REVOKE ALL ON FUNCTION public.{signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION public.{signature} TO {role}")


def downgrade() -> None:
    for signature in FUNCTIONS:
        op.execute(f"DROP FUNCTION public.{signature}")
    op.execute("DROP POLICY web_reject ON drafts")
    op.execute("DROP POLICY web_select ON drafts")
    op.execute("REVOKE SELECT, UPDATE (status) ON drafts FROM rubrica_web")
    op.execute("DROP TRIGGER appeal_proposed ON grade_change_proposals")
    op.execute("DROP FUNCTION public.mark_appeal_proposed()")
    op.drop_index("uq_grade_change_proposals_pending", "grade_change_proposals")
    op.drop_column("drafts", "created_at")
