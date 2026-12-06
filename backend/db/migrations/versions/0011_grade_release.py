"""Release grades, decide appeals, record manual grades and accept answer keys (D3, C05, C08).

The release role still has no broad table rights. Each state change is one
SECURITY DEFINER function that re-reads the instructor's enrollment and the
course from the transaction-local context (C31), checks every score against
the rubric in the database, and refuses anything else by returning NULL.
`release_session_is_fresh` (0010) is called by the service in the same
transaction before any of these.

Revision ID: 0011
Revises: 0010
"""

# Function DDL interpolates only static SQL fragments defined in this revision.
# ruff: noqa: S608
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

_ACTOR = "current_setting('rubrica.actor_kind', true)"
_USER = "NULLIF(current_setting('rubrica.user_id', true), '')::uuid"
_COURSE = "NULLIF(current_setting('rubrica.course_id', true), '')::uuid"

# The caller is an instructor enrolled in the context course, and the row's
# assignment `a` belongs to that course. Used inside every function below.
_INSTRUCTOR_OF = f"""
    {_ACTOR} = 'instructor' AND a.course_id = {_COURSE}
    AND EXISTS (
        SELECT 1 FROM public.enrollments e
        WHERE e.course_id = a.course_id AND e.user_id = {_USER} AND e.role = 'instructor'
    )
"""

FUNCTIONS = {
    # Returns the total when `scores` names every criterion of the assignment
    # exactly once, each a JSON number from 0 to its maximum in steps of 0.5;
    # otherwise NULL. Not granted to any runtime role.
    "release_scores_total(uuid, jsonb)": """
        CREATE FUNCTION public.release_scores_total(wanted_assignment uuid, scores jsonb)
        RETURNS numeric LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT CASE WHEN jsonb_typeof(scores) = 'object'
                AND EXISTS (
                    SELECT 1 FROM public.rubric_criteria r WHERE r.assignment_id = wanted_assignment
                )
                AND NOT EXISTS (
                    SELECT 1 FROM jsonb_object_keys(scores) k
                    WHERE NOT EXISTS (
                        SELECT 1 FROM public.rubric_criteria r
                        WHERE r.assignment_id = wanted_assignment AND r.id::text = k
                    )
                )
                AND NOT EXISTS (
                    SELECT 1 FROM public.rubric_criteria r
                    WHERE r.assignment_id = wanted_assignment
                      AND CASE WHEN jsonb_typeof(scores -> r.id::text) IS DISTINCT FROM 'number'
                               THEN true
                               ELSE (scores ->> r.id::text)::numeric NOT BETWEEN 0 AND r.max_points
                                    OR mod((scores ->> r.id::text)::numeric * 2, 1) <> 0
                          END
                )
            THEN (
                SELECT sum((scores ->> r.id::text)::numeric) FROM public.rubric_criteria r
                WHERE r.assignment_id = wanted_assignment
            )
            END;
        $$;
    """,
    # What the release service needs to compute the proposed scores of one
    # approved grade: its flags, the two attempts' scores and the rubric.
    "release_grade_inputs(uuid)": f"""
        CREATE FUNCTION public.release_grade_inputs(wanted_grade uuid)
        RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT jsonb_build_object(
                'assignment_id', a.id,
                'flags', g.flags,
                'results', COALESCE((
                    SELECT jsonb_agg(gr.scores ORDER BY gr.attempt)
                    FROM public.grading_results gr
                    WHERE gr.id = ANY(g.result_ids) AND gr.submission_id = g.submission_id
                      AND gr.validator_status <> 'rejected'
                ), '[]'::jsonb),
                'criteria', (
                    SELECT jsonb_agg(jsonb_build_object(
                        'id', r.id, 'kind', r.kind, 'max_points', r.max_points
                    ) ORDER BY r.position)
                    FROM public.rubric_criteria r WHERE r.assignment_id = a.id
                )
            )
            FROM public.proposed_grades g
            JOIN public.submissions s ON s.id = g.submission_id
            JOIN public.assignments a ON a.id = s.assignment_id
            WHERE g.id = wanted_grade AND g.status = 'approved' AND g.approved_by = {_USER}
              AND {_INSTRUCTOR_OF};
        $$;
    """,
    # approved -> released with the final scores. Only the instructor who
    # approved it may release it, and only with a complete, in-range score set.
    "release_grade_final(uuid, jsonb)": f"""
        CREATE FUNCTION public.release_grade_final(wanted_grade uuid, wanted_scores jsonb)
        RETURNS numeric LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
            WITH target AS (
                SELECT g.id, public.release_scores_total(a.id, wanted_scores) AS total
                FROM public.proposed_grades g
                JOIN public.submissions s ON s.id = g.submission_id
                JOIN public.assignments a ON a.id = s.assignment_id
                WHERE g.id = wanted_grade AND g.status = 'approved'
                  AND g.approved_by = {_USER} AND g.approved_at IS NOT NULL
                  AND {_INSTRUCTOR_OF}
                FOR UPDATE OF g
            ), released AS (
                UPDATE public.proposed_grades g
                SET status = 'released', released_at = statement_timestamp(),
                    final_scores = wanted_scores, final_total = t.total
                FROM target t
                WHERE g.id = t.id AND t.total IS NOT NULL
                RETURNING g.final_total
            )
            SELECT final_total FROM released;
        $$;
    """,
    # Who to tell, and nothing else: the roster address and instructor-written
    # titles. No model-written text is reachable from here (C08).
    "release_notification_target(uuid)": f"""
        CREATE FUNCTION public.release_notification_target(wanted_grade uuid)
        RETURNS TABLE (roster_email text, assignment_title text, course_code text, course_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT u.email, a.title, c.code, c.id
            FROM public.proposed_grades g
            JOIN public.submissions s ON s.id = g.submission_id
            JOIN public.users u ON u.id = s.student_id
            JOIN public.assignments a ON a.id = s.assignment_id
            JOIN public.courses c ON c.id = a.course_id
            WHERE g.id = wanted_grade AND g.status = 'released' AND {_INSTRUCTOR_OF};
        $$;
    """,
    # Accept merges the proposal's scores into the released grade; reject only
    # closes the proposal. Either way the appeal is decided. Returns the
    # before and after values for the audit row, or NULL when refused.
    "release_decide_proposal(uuid, boolean)": f"""
        CREATE FUNCTION public.release_decide_proposal(wanted_proposal uuid, accept boolean)
        RETURNS jsonb LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
            WITH target AS (
                SELECT p.id, p.appeal_id, g.id AS grade_id, a.id AS assignment_id,
                       g.final_scores AS before, g.final_total AS before_total,
                       CASE WHEN accept THEN g.final_scores || p.proposed_scores
                            ELSE g.final_scores END AS after
                FROM public.grade_change_proposals p
                JOIN public.appeals ap ON ap.id = p.appeal_id
                JOIN public.proposed_grades g
                  ON g.submission_id = p.submission_id AND g.status = 'released'
                JOIN public.submissions s ON s.id = p.submission_id
                JOIN public.assignments a ON a.id = s.assignment_id
                WHERE p.id = wanted_proposal AND p.status = 'pending'
                  AND ap.status <> 'decided' AND g.final_scores IS NOT NULL
                  AND jsonb_typeof(p.proposed_scores) = 'object'
                  AND {_INSTRUCTOR_OF}
                FOR UPDATE OF p, ap, g
            ), checked AS (
                SELECT t.*, public.release_scores_total(t.assignment_id, t.after) AS total
                FROM target t
            ), grade AS (
                UPDATE public.proposed_grades g
                SET final_scores = c.after, final_total = c.total
                FROM checked c
                WHERE accept AND g.id = c.grade_id AND c.total IS NOT NULL
                RETURNING g.id
            ), decided AS (
                UPDATE public.grade_change_proposals p
                SET status = CASE WHEN accept THEN 'accepted' ELSE 'rejected' END,
                    decided_by = {_USER}, decided_at = statement_timestamp()
                FROM checked c
                WHERE p.id = c.id AND c.total IS NOT NULL
                RETURNING p.appeal_id
            ), appeal AS (
                UPDATE public.appeals ap SET status = 'decided'
                FROM decided d WHERE ap.id = d.appeal_id
                RETURNING ap.id
            )
            SELECT jsonb_build_object(
                'grade_id', c.grade_id, 'appeal_id', c.appeal_id,
                'before', c.before, 'before_total', c.before_total,
                'after', c.after, 'after_total', c.total
            )
            FROM checked c WHERE c.total IS NOT NULL;
        $$;
    """,
    # A manual-queue item becomes a released grade with the instructor's
    # scores. Refused when the submission already has an approved or released
    # grade, when the item is resolved, or when any score is out of range.
    "release_manual_grade(uuid, jsonb)": f"""
        CREATE FUNCTION public.release_manual_grade(wanted_item uuid, wanted_scores jsonb)
        RETURNS uuid LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
            WITH item AS (
                SELECT q.id, q.submission_id,
                       public.release_scores_total(a.id, wanted_scores) AS total
                FROM public.manual_queue q
                JOIN public.submissions s ON s.id = q.submission_id
                JOIN public.assignments a ON a.id = s.assignment_id
                WHERE q.id = wanted_item AND q.resolved_at IS NULL
                  AND NOT EXISTS (
                      SELECT 1 FROM public.proposed_grades g
                      WHERE g.submission_id = q.submission_id
                        AND g.status IN ('approved', 'released')
                  )
                  AND {_INSTRUCTOR_OF}
                FOR UPDATE OF q
            ), grade AS (
                INSERT INTO public.proposed_grades (
                    id, submission_id, result_ids, status, flags,
                    approved_by, approved_at, released_at, final_scores, final_total
                )
                SELECT gen_random_uuid(), i.submission_id, '{{}}', 'released',
                       '{{"manual": true}}'::jsonb, {_USER}, statement_timestamp(),
                       statement_timestamp(), wanted_scores, i.total
                FROM item i WHERE i.total IS NOT NULL
                RETURNING id
            ), resolved AS (
                UPDATE public.manual_queue q
                SET resolved_by = {_USER}, resolved_at = statement_timestamp()
                FROM item i WHERE q.id = i.id AND i.total IS NOT NULL
                RETURNING q.id
            )
            SELECT id FROM grade;
        $$;
    """,
    # draft -> approved for every draft key of one assignment (D6 accept).
    "release_accept_answer_keys(uuid)": f"""
        CREATE FUNCTION public.release_accept_answer_keys(wanted_assignment uuid)
        RETURNS integer LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
            WITH accepted AS (
                UPDATE public.answer_keys k SET status = 'approved', approved_by = {_USER}
                FROM public.assignments a
                WHERE k.assignment_id = wanted_assignment AND a.id = k.assignment_id
                  AND k.status = 'draft' AND {_INSTRUCTOR_OF}
                RETURNING k.id
            )
            SELECT count(*)::integer FROM accepted;
        $$;
    """,
    # Released grades for the instructor's CSV export (C09). The web role
    # still can't read other users' rows; it gets these columns only.
    "export_released_grades(uuid)": f"""
        CREATE FUNCTION public.export_released_grades(wanted_assignment uuid)
        RETURNS TABLE (
            student_name text, student_email text, final_scores jsonb,
            final_total numeric, released_at timestamptz
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT u.display_name, u.email, g.final_scores, g.final_total, g.released_at
            FROM public.proposed_grades g
            JOIN public.submissions s ON s.id = g.submission_id
            JOIN public.users u ON u.id = s.student_id
            JOIN public.assignments a ON a.id = s.assignment_id
            WHERE a.id = wanted_assignment AND g.status = 'released' AND {_INSTRUCTOR_OF}
            ORDER BY u.display_name, u.email;
        $$;
    """,
    "export_grade_columns(uuid)": f"""
        CREATE FUNCTION public.export_grade_columns(wanted_assignment uuid)
        RETURNS TABLE (criterion_id uuid, label text, max_points numeric)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT r.id, r.label, r.max_points
            FROM public.rubric_criteria r
            JOIN public.assignments a ON a.id = r.assignment_id
            WHERE a.id = wanted_assignment AND {_INSTRUCTOR_OF}
            ORDER BY r.position;
        $$;
    """,
}

GRANTEES = {
    "release_grade_inputs(uuid)": "rubrica_release",
    "release_grade_final(uuid, jsonb)": "rubrica_release",
    "release_notification_target(uuid)": "rubrica_release",
    "release_decide_proposal(uuid, boolean)": "rubrica_release",
    "release_manual_grade(uuid, jsonb)": "rubrica_release",
    "release_accept_answer_keys(uuid)": "rubrica_release",
    "export_released_grades(uuid)": "rubrica_web",
    "export_grade_columns(uuid)": "rubrica_web",
}


def upgrade() -> None:
    op.add_column(
        "proposed_grades",
        sa.Column("final_scores", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column("proposed_grades", sa.Column("final_total", sa.Numeric(), nullable=True))
    for signature, sql in FUNCTIONS.items():
        op.execute(sql)
        op.execute(f"REVOKE ALL ON FUNCTION public.{signature} FROM PUBLIC")
        if signature in GRANTEES:
            op.execute(f"GRANT EXECUTE ON FUNCTION public.{signature} TO {GRANTEES[signature]}")


def downgrade() -> None:
    for signature in reversed(FUNCTIONS):
        op.execute(f"DROP FUNCTION public.{signature}")
    op.drop_column("proposed_grades", "final_total")
    op.drop_column("proposed_grades", "final_scores")
