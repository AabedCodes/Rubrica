"""Start, finish and review grading runs (C5; C29, C30, C31, C36; T-04).

- A run covers only submissions that still need a grade: none proposed, approved or released,
  and nothing waiting in the manual queue. A second run picks up what the first one left.
- One active run per assignment. A run older than its token (STALE) no longer counts.
- rubrica_web gets no table rights here, only SECURITY DEFINER functions that re-check that
  the caller teaches the course.

Revision ID: 0015
Revises: 0014
"""

# Function DDL interpolates only static SQL fragments defined in this revision.
# ruff: noqa: S608
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

_ACTOR = "current_setting('rubrica.actor_kind', true)"
_USER = "NULLIF(current_setting('rubrica.user_id', true), '')::uuid"
_COURSE = "NULLIF(current_setting('rubrica.course_id', true), '')::uuid"
_RUN = "NULLIF(current_setting('rubrica.run_id', true), '')::uuid"
_INSTRUCTOR = f"{_ACTOR} = 'instructor' AND public.context_course_member()"
STALE = "interval '36 minutes'"  # the run token lasts 35 (backend/app/routes/grading.py)

# One proposed grade `g` of assignment `a`, as stored. The web app computes the totals.
_GRADE = """
    'id', g.id, 'submission_id', g.submission_id, 'status', g.status, 'flags', g.flags,
    'student', (
        SELECT jsonb_build_object('id', u.id, 'display_name', u.display_name)
        FROM public.users u WHERE u.id = s.student_id
    ),
    'max_total', (
        SELECT sum(r.max_points) FROM public.rubric_criteria r WHERE r.assignment_id = a.id
    ),
    'final_scores', g.final_scores,
    'results', (
        SELECT COALESCE(jsonb_agg(jsonb_build_object(
            'scores', gr.scores, 'feedback', gr.feedback, 'quotes', gr.quotes
        ) ORDER BY gr.attempt), '[]'::jsonb)
        FROM public.grading_results gr
        WHERE gr.id = ANY(g.result_ids) AND gr.submission_id = g.submission_id
          AND gr.validator_status <> 'rejected'
    )
"""

FUNCTIONS = {
    # Not granted to any runtime role.
    "submission_needs_grade(uuid)": (
        "",
        """
        CREATE FUNCTION public.submission_needs_grade(wanted uuid)
        RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT NOT EXISTS (
                SELECT 1 FROM public.proposed_grades g
                WHERE g.submission_id = wanted AND g.status <> 'rejected'
            ) AND NOT EXISTS (
                SELECT 1 FROM public.manual_queue q
                WHERE q.submission_id = wanted AND q.resolved_at IS NULL
            );
        $$;
        """,
    ),
    "run_ungraded_submissions()": (
        "rubrica_mcp, rubrica_grading",
        f"""
        CREATE FUNCTION public.run_ungraded_submissions()
        RETURNS SETOF uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT s.id
            FROM public.grading_runs r
            JOIN public.assignments a ON a.id = r.assignment_id AND a.course_id = {_COURSE}
            JOIN public.submissions s ON s.assignment_id = a.id
            WHERE {_ACTOR} = 'grading_run' AND r.id = {_RUN}
              AND public.submission_needs_grade(s.id)
            ORDER BY s.id;
        $$;
        """,
    ),
    # The run's ID and how many submissions it covers; NULL when refused (not a published
    # assignment of this course, or a run is already active). With `paused`, the submissions
    # go to the manual queue instead (C30).
    "start_grading_run(uuid, boolean)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.start_grading_run(wanted uuid, paused boolean)
        RETURNS jsonb LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
        DECLARE new_id uuid := gen_random_uuid(); waiting uuid[];
        BEGIN
            PERFORM 1 FROM public.assignments a
            WHERE a.id = wanted AND a.course_id = {_COURSE} AND a.status = 'published'
              AND {_INSTRUCTOR}
            FOR UPDATE;
            IF NOT FOUND THEN RETURN NULL; END IF;
            UPDATE public.grading_runs SET status = 'failed', ended_at = now()
            WHERE assignment_id = wanted AND status = 'running' AND started_at < now() - {STALE};
            IF EXISTS (
                SELECT 1 FROM public.grading_runs
                WHERE assignment_id = wanted AND status = 'running'
            ) THEN RETURN NULL; END IF;
            SELECT COALESCE(array_agg(s.id), '{{}}') INTO waiting FROM public.submissions s
            WHERE s.assignment_id = wanted AND public.submission_needs_grade(s.id);
            INSERT INTO public.grading_runs (id, assignment_id, started_by, status, ended_at)
            VALUES (
                new_id, wanted, {_USER},
                CASE WHEN paused THEN 'paused' WHEN cardinality(waiting) = 0 THEN 'finished'
                     ELSE 'running' END,
                CASE WHEN paused OR cardinality(waiting) = 0 THEN now() END
            );
            IF paused THEN
                INSERT INTO public.manual_queue (id, submission_id, reason_code)
                SELECT gen_random_uuid(), w, 'paused' FROM unnest(waiting) w;
            END IF;
            RETURN jsonb_build_object('run_id', new_id, 'submissions', cardinality(waiting));
        END $$;
        """,
    ),
    # The grading agent ends its own run; the web app ends one it couldn't hand over.
    "end_grading_run(uuid, text)": (
        "rubrica_web, rubrica_grading",
        f"""
        CREATE FUNCTION public.end_grading_run(wanted uuid, outcome text)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
            WITH ended AS (
                UPDATE public.grading_runs r SET status = outcome, ended_at = now()
                FROM public.assignments a
                WHERE r.id = wanted AND r.status = 'running' AND outcome <> 'running'
                  AND a.id = r.assignment_id AND a.course_id = {_COURSE}
                  AND (({_ACTOR} = 'grading_run' AND r.id = {_RUN}) OR ({_INSTRUCTOR}))
                RETURNING r.id
            )
            SELECT EXISTS (SELECT 1 FROM ended);
        $$;
        """,
    ),
    # Course of an assignment, proposed grade or submission, for instructors who teach it.
    "grading_course(text, uuid)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.grading_course(record_kind text, wanted uuid)
        RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT a.course_id
            FROM public.assignments a
            JOIN public.enrollments e
              ON e.course_id = a.course_id AND e.user_id = {_USER} AND e.role = 'instructor'
            WHERE {_ACTOR} = 'instructor' AND a.id = CASE record_kind
                WHEN 'assignment' THEN wanted
                WHEN 'submission' THEN (
                    SELECT s.assignment_id FROM public.submissions s WHERE s.id = wanted
                )
                WHEN 'grade' THEN (
                    SELECT s.assignment_id FROM public.proposed_grades g
                    JOIN public.submissions s ON s.id = g.submission_id WHERE g.id = wanted
                )
            END;
        $$;
        """,
    ),
    "assignment_grades(uuid)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.assignment_grades(wanted uuid)
        RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT COALESCE(jsonb_agg(jsonb_build_object({_GRADE}) ORDER BY g.id), '[]'::jsonb)
            FROM public.proposed_grades g
            JOIN public.submissions s ON s.id = g.submission_id
            JOIN public.assignments a ON a.id = s.assignment_id
            WHERE a.id = wanted AND a.course_id = {_COURSE} AND {_INSTRUCTOR};
        $$;
        """,
    ),
    "grade_detail(uuid)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.grade_detail(wanted uuid)
        RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT jsonb_build_object({_GRADE},
                'assignment_id', a.id, 'assignment_title', a.title,
                'text', COALESCE(NULLIF(s.extracted_text, ''), s.body_text, ''),
                'criteria', (
                    SELECT jsonb_agg(jsonb_build_object(
                        'id', r.id, 'label', r.label, 'kind', r.kind, 'max_points', r.max_points,
                        'answer', s.objective_answers ->> r.id::text,
                        'expected', (
                            SELECT k.expected FROM public.answer_keys k
                            WHERE k.criterion_id = r.id AND k.status = 'approved'
                            ORDER BY k.version DESC LIMIT 1
                        )
                    ) ORDER BY r.position)
                    FROM public.rubric_criteria r WHERE r.assignment_id = a.id
                ),
                'citations', (
                    SELECT COALESCE(jsonb_agg(jsonb_build_object(
                        'url', w.url, 'claim', v.claim, 'verdict', v.verdict
                    ) ORDER BY w.url), '[]'::jsonb)
                    FROM public.citation_verdicts v
                    JOIN public.web_snapshots w ON w.id = v.snapshot_id
                    WHERE v.result_id = ANY(g.result_ids)
                )
            )
            FROM public.proposed_grades g
            JOIN public.submissions s ON s.id = g.submission_id
            JOIN public.assignments a ON a.id = s.assignment_id
            WHERE g.id = wanted AND a.course_id = {_COURSE} AND {_INSTRUCTOR};
        $$;
        """,
    ),
    # C36: exactly the string the grader read (GradeSubmission._load).
    "graded_text(uuid)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.graded_text(wanted uuid)
        RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT COALESCE(NULLIF(s.extracted_text, ''), s.body_text, '')
            FROM public.submissions s
            JOIN public.assignments a ON a.id = s.assignment_id
            WHERE s.id = wanted AND a.course_id = {_COURSE} AND {_INSTRUCTOR};
        $$;
        """,
    ),
}


def upgrade() -> None:
    for signature, (roles, sql) in FUNCTIONS.items():
        op.execute(sql)
        op.execute(f"REVOKE ALL ON FUNCTION public.{signature} FROM PUBLIC")
        if roles:
            op.execute(f"GRANT EXECUTE ON FUNCTION public.{signature} TO {roles}")


def downgrade() -> None:
    for signature in reversed(FUNCTIONS):
        op.execute(f"DROP FUNCTION public.{signature}")
