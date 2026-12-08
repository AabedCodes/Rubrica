"""Database side of the course routes (D6, D7; C20, C29, C31, C36; T-01, T-26, T-27).

As in 0014 and 0015, rubrica_web gets no new table rights, only SECURITY DEFINER functions
that re-check the caller's enrollment.

- Saving a key adds a draft version. The approved key stays in use until the release service
  accepts the draft (re-auth), so a stolen session can't switch objective marking off.
- A submission can be replaced until its due date, but not once grading has started on it.
- A submission whose PDF hasn't been read yet is not graded; one whose PDF can't be read goes
  to the manual queue.
- Typed text and PDF text are graded together. Before, the PDF's text replaced the typed text.

Revision ID: 0018
Revises: 0017
"""

# Function DDL interpolates only static SQL fragments defined in this revision.
# ruff: noqa: S608
import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

_ACTOR = "current_setting('rubrica.actor_kind', true)"
_USER = "NULLIF(current_setting('rubrica.user_id', true), '')::uuid"
_COURSE = "NULLIF(current_setting('rubrica.course_id', true), '')::uuid"
_MEMBER = "public.context_course_member()"
_INSTRUCTOR = f"{_ACTOR} = 'instructor' AND {_MEMBER}"
_STUDENT = f"{_ACTOR} = 'student' AND {_MEMBER}"
_VISIBLE = (
    f"a.course_id = {_COURSE} AND {_MEMBER} AND ({_ACTOR} = 'instructor' OR a.status = 'published')"  # noqa: E501
)
_SQL = "VOLATILE SECURITY DEFINER SET search_path = pg_catalog"
_PERSON = """(
    SELECT jsonb_build_object('id', u.id, 'display_name', u.display_name, 'role', u.role)
    FROM public.users u WHERE u.id = {0}
)"""

FUNCTIONS = {
    # Course of a record in a URL, for members who may know it exists.
    "content_course(text, uuid)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.content_course(record_kind text, wanted uuid)
        RETURNS uuid LANGUAGE sql {_SQL} AS $$
            SELECT r.course_id FROM (
                SELECT a.course_id, a.status = 'draft' AS staff_only FROM public.assignments a
                WHERE record_kind = 'assignment' AND a.id = wanted
                UNION ALL
                SELECT m.course_id, true FROM public.materials m
                WHERE record_kind = 'material' AND m.id = wanted
                UNION ALL
                SELECT p.course_id, false FROM public.blog_posts p
                WHERE record_kind = 'post' AND p.id = wanted
                UNION ALL
                SELECT p.course_id, false FROM public.blog_comments c
                JOIN public.blog_posts p ON p.id = c.post_id
                WHERE record_kind = 'comment' AND c.id = wanted
                UNION ALL
                SELECT a.course_id, true FROM public.manual_queue q
                JOIN public.submissions s ON s.id = q.submission_id
                JOIN public.assignments a ON a.id = s.assignment_id
                WHERE record_kind = 'queue' AND q.id = wanted
            ) r
            JOIN public.enrollments e
              ON e.course_id = r.course_id AND e.user_id = {_USER} AND e.role = {_ACTOR}
            WHERE {_ACTOR} = 'instructor' OR ({_ACTOR} = 'student' AND NOT r.staff_only);
        $$;
        """,
    ),
    "assignment_detail(uuid)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.assignment_detail(wanted uuid)
        RETURNS jsonb LANGUAGE sql {_SQL} AS $$
            SELECT jsonb_build_object(
                'id', a.id, 'course_id', a.course_id, 'title', a.title, 'status', a.status,
                'due_at', a.due_at, 'instructions', a.instructions, 'version', a.version,
                'criteria', (
                    SELECT COALESCE(jsonb_agg(jsonb_build_object(
                        'id', r.id, 'position', r.position, 'label', r.label,
                        'max_points', r.max_points, 'kind', r.kind
                    ) ORDER BY r.position), '[]'::jsonb)
                    FROM public.rubric_criteria r WHERE r.assignment_id = a.id
                )
            )
            FROM public.assignments a WHERE a.id = wanted AND {_VISIBLE};
        $$;
        """,
    ),
    # New criterion IDs, so the old key goes too. Drafts only.
    "save_rubric(uuid, jsonb)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.save_rubric(wanted uuid, criteria jsonb)
        RETURNS boolean LANGUAGE plpgsql {_SQL} AS $$
        BEGIN
            UPDATE public.assignments a SET version = a.version + 1
            WHERE a.id = wanted AND a.course_id = {_COURSE} AND a.status = 'draft'
              AND {_INSTRUCTOR};
            IF NOT FOUND THEN RETURN false; END IF;
            DELETE FROM public.answer_keys WHERE assignment_id = wanted;
            DELETE FROM public.rubric_criteria WHERE assignment_id = wanted;
            INSERT INTO public.rubric_criteria
                (id, assignment_id, label, max_points, kind, position)
            SELECT gen_random_uuid(), wanted, c.row ->> 'label',
                   (c.row ->> 'max_points')::numeric, c.row ->> 'kind', c.n - 1
            FROM jsonb_array_elements(criteria) WITH ORDINALITY AS c(row, n);
            RETURN true;
        END $$;
        """,
    ),
    # The saved draft if there is one, otherwise the approved key.
    "answer_key_detail(uuid)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.answer_key_detail(wanted uuid)
        RETURNS jsonb LANGUAGE sql {_SQL} AS $$
            SELECT jsonb_build_object(
                'assignment_id', wanted, 'status', k.status, 'version', max(k.version),
                'entries', jsonb_agg(jsonb_build_object(
                    'criterion_id', k.criterion_id, 'content', k.content, 'expected', k.expected
                ) ORDER BY r.position)
            )
            FROM public.answer_keys k
            JOIN public.rubric_criteria r ON r.id = k.criterion_id
            JOIN public.assignments a ON a.id = k.assignment_id
            WHERE a.id = wanted AND a.course_id = {_COURSE} AND {_INSTRUCTOR}
            GROUP BY k.status ORDER BY k.status = 'draft' DESC LIMIT 1;
        $$;
        """,
    ),
    "save_answer_key(uuid, jsonb)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.save_answer_key(wanted uuid, entries jsonb)
        RETURNS boolean LANGUAGE plpgsql {_SQL} AS $$
        DECLARE next_version integer;
        BEGIN
            PERFORM 1 FROM public.assignments a
            WHERE a.id = wanted AND a.course_id = {_COURSE} AND {_INSTRUCTOR} FOR UPDATE;
            IF NOT FOUND THEN RETURN false; END IF;
            DELETE FROM public.answer_keys WHERE assignment_id = wanted AND status = 'draft';
            SELECT COALESCE(max(version), 0) + 1 INTO next_version
            FROM public.answer_keys WHERE assignment_id = wanted;
            INSERT INTO public.answer_keys
                (id, assignment_id, criterion_id, content, expected, status, version)
            SELECT gen_random_uuid(), wanted, (e ->> 'criterion_id')::uuid, e ->> 'content',
                   NULLIF(e -> 'expected', 'null'::jsonb), 'draft', next_version
            FROM jsonb_array_elements(entries) e;
            RETURN true;
        END $$;
        """,
    ),
    # The caller's submission, new or replaced: its ID and the file it replaced, or an error
    # code from §10.1. `file` is the stored upload's ID; the parser job is queued with it.
    "submit_work(uuid, text, jsonb, uuid, text)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.submit_work(
            wanted uuid, body text, answers jsonb, file uuid, digest text
        )
        RETURNS jsonb LANGUAGE plpgsql {_SQL} AS $$
        DECLARE due timestamptz; sub uuid; old_file text;
        BEGIN
            -- The same lock as start_grading_run: a run and a replacement can't overlap.
            SELECT a.due_at INTO due FROM public.assignments a
            WHERE a.id = wanted AND a.course_id = {_COURSE} AND a.status = 'published'
              AND {_STUDENT} FOR UPDATE;
            IF NOT FOUND THEN RETURN jsonb_build_object('error', 'not_found'); END IF;
            IF now() > due THEN RETURN jsonb_build_object('error', 'deadline_passed'); END IF;
            IF EXISTS (
                SELECT 1 FROM jsonb_object_keys(answers) k WHERE NOT EXISTS (
                    SELECT 1 FROM public.rubric_criteria r
                    WHERE r.assignment_id = wanted AND r.kind = 'objective' AND r.id::text = k
                )
            ) THEN RETURN jsonb_build_object('error', 'invalid_request'); END IF;
            SELECT s.id, s.file_ref INTO sub, old_file FROM public.submissions s
            WHERE s.assignment_id = wanted AND s.student_id = {_USER};
            IF sub IS NULL THEN
                sub := gen_random_uuid();
                INSERT INTO public.submissions
                    (id, assignment_id, student_id, body_text, objective_answers, file_ref, sha256)
                VALUES (sub, wanted, {_USER}, body, answers, file::text, digest);
            ELSIF EXISTS (SELECT 1 FROM public.grading_results WHERE submission_id = sub)
                OR EXISTS (SELECT 1 FROM public.proposed_grades WHERE submission_id = sub)
                OR EXISTS (SELECT 1 FROM public.manual_queue WHERE submission_id = sub)
                OR EXISTS (
                    SELECT 1 FROM public.grading_runs
                    WHERE assignment_id = wanted AND status = 'running'
                      AND started_at > now() - interval '36 minutes'
                )
            THEN RETURN jsonb_build_object('error', 'invalid_request');
            ELSE
                UPDATE public.submissions
                SET body_text = body, objective_answers = answers, file_ref = file::text,
                    sha256 = digest, extracted_text = NULL, submitted_at = now()
                WHERE id = sub;
            END IF;
            IF file IS NOT NULL THEN
                INSERT INTO public.jobs (id, kind, status, payload)
                VALUES (gen_random_uuid(), 'parse_submission', 'queued', jsonb_build_object(
                    'submission_id', sub, 'upload_id', file, 'course_id', {_COURSE},
                    'content_type', 'application/pdf'
                ));
            END IF;
            RETURN jsonb_build_object('id', sub, 'old_file', old_file);
        END $$;
        """,
    ),
    # The caller's own submission. The grade appears only once it is released (R10).
    "my_submission(uuid)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.my_submission(wanted uuid)
        RETURNS jsonb LANGUAGE sql {_SQL} AS $$
            SELECT jsonb_build_object(
                'id', s.id, 'submitted_at', s.submitted_at,
                'body_text', COALESCE(s.body_text, ''),
                'objective_answers', s.objective_answers, 'has_file', s.file_ref IS NOT NULL,
                'criteria', (
                    SELECT jsonb_agg(jsonb_build_object(
                        'criterion_id', r.id, 'label', r.label, 'kind', r.kind,
                        'max_points', r.max_points
                    ) ORDER BY r.position)
                    FROM public.rubric_criteria r WHERE r.assignment_id = a.id
                ),
                'released', (
                    SELECT jsonb_build_object(
                        'released_at', g.released_at, 'final_scores', g.final_scores,
                        'results', (
                            SELECT COALESCE(jsonb_agg(jsonb_build_object(
                                'scores', gr.scores, 'feedback', gr.feedback
                            ) ORDER BY gr.attempt), '[]'::jsonb)
                            FROM public.grading_results gr
                            WHERE gr.id = ANY(g.result_ids) AND gr.submission_id = s.id
                              AND gr.validator_status <> 'rejected'
                        )
                    )
                    FROM public.proposed_grades g
                    WHERE g.submission_id = s.id AND g.status = 'released'
                    ORDER BY g.released_at DESC LIMIT 1
                )
            )
            FROM public.submissions s
            JOIN public.assignments a ON a.id = s.assignment_id
            WHERE a.id = wanted AND s.student_id = {_USER} AND a.status = 'published'
              AND a.course_id = {_COURSE} AND {_STUDENT};
        $$;
        """,
    ),
    # Called before a run starts. NULL unless the caller teaches the assignment's course.
    "queue_unreadable_files(uuid)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.queue_unreadable_files(wanted uuid)
        RETURNS bigint LANGUAGE sql {_SQL} AS $$
            WITH queued AS (
                INSERT INTO public.manual_queue (id, submission_id, reason_code)
                SELECT gen_random_uuid(), s.id, 'grader_error'
                FROM public.submissions s
                JOIN public.assignments a ON a.id = s.assignment_id
                WHERE a.id = wanted AND a.course_id = {_COURSE} AND {_INSTRUCTOR}
                  AND s.file_ref IS NOT NULL AND s.extracted_text IS NULL
                  AND EXISTS (
                      SELECT 1 FROM public.jobs j
                      WHERE j.kind = 'parse_submission' AND j.status = 'failed'
                        AND j.payload ->> 'upload_id' = s.file_ref
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM public.manual_queue q WHERE q.submission_id = s.id
                  )
                RETURNING id
            )
            SELECT count(*) FROM queued;
        $$;
        """,
    ),
    "course_materials()": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.course_materials()
        RETURNS jsonb LANGUAGE sql {_SQL} AS $$
            SELECT COALESCE(jsonb_agg(jsonb_build_object(
                'id', m.id, 'title', m.title, 'source_kind', m.source_kind, 'status', m.status,
                'uploaded_at', m.created_at,
                'parse_status', CASE
                    WHEN EXISTS (
                        SELECT 1 FROM public.material_chunks c WHERE c.material_id = m.id
                    ) THEN 'parsed'
                    WHEN EXISTS (
                        SELECT 1 FROM public.jobs j
                        WHERE j.kind = 'parse_material' AND j.status = 'failed'
                          AND j.payload ->> 'material_id' = m.id::text
                    ) THEN 'failed'
                    ELSE 'queued' END
            ) ORDER BY m.created_at DESC, m.title), '[]'::jsonb)
            FROM public.materials m WHERE m.course_id = {_COURSE} AND {_INSTRUCTOR};
        $$;
        """,
    ),
    # Chunk ID -> text. The route puts them in order; chunk IDs are derived from it.
    "material_chunk_texts(uuid)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.material_chunk_texts(wanted uuid)
        RETURNS jsonb LANGUAGE sql {_SQL} AS $$
            SELECT jsonb_build_object('version', m.version, 'chunks', (
                SELECT COALESCE(jsonb_object_agg(c.id, c.text), '{{}}'::jsonb)
                FROM public.material_chunks c WHERE c.material_id = m.id
            ))
            FROM public.materials m
            WHERE m.id = wanted AND m.course_id = {_COURSE} AND {_INSTRUCTOR};
        $$;
        """,
    ),
    "course_blog()": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.course_blog()
        RETURNS jsonb LANGUAGE sql {_SQL} AS $$
            SELECT COALESCE(jsonb_agg(jsonb_build_object(
                'id', p.id, 'author', {_PERSON.format("p.author_id")}, 'body', p.body,
                'created_at', p.created_at,
                'comments', (
                    SELECT COALESCE(jsonb_agg(jsonb_build_object(
                        'id', c.id, 'author', {_PERSON.format("c.author_id")}, 'body', c.body,
                        'created_at', c.created_at
                    ) ORDER BY c.created_at, c.id), '[]'::jsonb)
                    FROM public.blog_comments c WHERE c.post_id = p.id
                )
            ) ORDER BY p.created_at DESC, p.id), '[]'::jsonb)
            FROM public.blog_posts p WHERE p.course_id = {_COURSE} AND {_MEMBER};
        $$;
        """,
    ),
    # Deletes a post with its comments, or one comment. 0006's triggers remove the index.
    "delete_blog_entry(text, uuid)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.delete_blog_entry(record_kind text, wanted uuid)
        RETURNS boolean LANGUAGE plpgsql {_SQL} AS $$
        BEGIN
            IF NOT ({_INSTRUCTOR}) THEN RETURN false; END IF;
            IF record_kind = 'comment' THEN
                DELETE FROM public.blog_comments c USING public.blog_posts p
                WHERE c.id = wanted AND p.id = c.post_id AND p.course_id = {_COURSE};
                RETURN FOUND;
            END IF;
            PERFORM 1 FROM public.blog_posts WHERE id = wanted AND course_id = {_COURSE}
            FOR UPDATE;
            IF NOT FOUND THEN RETURN false; END IF;
            DELETE FROM public.blog_comments WHERE post_id = wanted;
            DELETE FROM public.blog_posts WHERE id = wanted;
            RETURN true;
        END $$;
        """,
    ),
    "course_manual_queue()": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.course_manual_queue()
        RETURNS jsonb LANGUAGE sql {_SQL} AS $$
            SELECT COALESCE(jsonb_agg(jsonb_build_object(
                'id', q.id, 'submission_id', q.submission_id, 'assignment_id', a.id,
                'assignment_title', a.title,
                'student', {_PERSON.format("s.student_id")} - 'role',
                'reason_code', q.reason_code, 'created_at', q.created_at,
                'resolved_at', q.resolved_at
            ) ORDER BY q.created_at DESC, q.id), '[]'::jsonb)
            FROM public.manual_queue q
            JOIN public.submissions s ON s.id = q.submission_id
            JOIN public.assignments a ON a.id = s.assignment_id
            WHERE a.course_id = {_COURSE} AND {_INSTRUCTOR};
        $$;
        """,
    ),
    # The course's newest audit rows and alerts, and whether the whole chain is intact. Like
    # backend.common.audit.verify_chain, the check doesn't call audit_event_hash().
    "course_audit(integer)": (
        "rubrica_web",
        f"""
        CREATE FUNCTION public.course_audit(max_rows integer)
        RETURNS jsonb LANGUAGE sql {_SQL} SET timezone = 'UTC' AS $$
            WITH links AS (
                SELECT l.ts, l.id, l.prev_hash, l.hash,
                       lag(l.hash, 1, repeat('0', 64)) OVER (ORDER BY l.ts, l.id) AS prior,
                       (to_jsonb(l) - 'prev_hash' - 'hash')::text AS body
                FROM public.audit_log l WHERE {_INSTRUCTOR}
            ), broken AS (
                SELECT ts, id FROM links
                WHERE prev_hash <> prior
                   OR hash <> encode(sha256(convert_to(prior || body, 'UTF8')), 'hex')
                ORDER BY ts, id LIMIT 1
            ), tail AS (
                SELECT COALESCE(
                    (SELECT hash FROM links ORDER BY ts DESC, id DESC LIMIT 1), repeat('0', 64)
                ) = (SELECT h.hash FROM public.audit_head h WHERE h.singleton) AS whole
            )
            SELECT jsonb_build_object(
                'chain', jsonb_build_object(
                    'status', CASE WHEN NOT EXISTS (SELECT 1 FROM broken)
                                    AND (SELECT whole FROM tail) THEN 'intact' ELSE 'broken' END,
                    'rows_checked', (SELECT count(*) FROM links),
                    'first_broken_row', (SELECT id FROM broken)
                ),
                'alerts', (
                    SELECT COALESCE(jsonb_agg(jsonb_build_object(
                        'id', x.id, 'rule', x.rule, 'severity', x.severity,
                        'created_at', x.created_at, 'details', x.details,
                        'acknowledged_by', x.acknowledged_by
                    ) ORDER BY x.created_at DESC), '[]'::jsonb)
                    FROM (
                        SELECT * FROM public.alerts WHERE course_id = {_COURSE}
                        ORDER BY created_at DESC LIMIT max_rows
                    ) x
                ),
                'rows', (
                    SELECT COALESCE(jsonb_agg(
                        (to_jsonb(r) - 'prev_hash' - 'hash') || jsonb_build_object(
                            'actor_display', COALESCE(
                                (SELECT u.display_name FROM public.users u
                                 WHERE u.id::text = r.actor_id), r.actor_id)
                        ) ORDER BY r.ts DESC, r.id DESC), '[]'::jsonb)
                    FROM (
                        SELECT * FROM public.audit_log WHERE course_id = {_COURSE}
                        ORDER BY ts DESC, id DESC LIMIT max_rows
                    ) r
                )
            )
            WHERE {_INSTRUCTOR};
        $$;
        """,
    ),
}


def _needs_grade(extra: str) -> None:
    op.execute(f"""
        CREATE OR REPLACE FUNCTION public.submission_needs_grade(wanted uuid)
        RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT NOT EXISTS (
                SELECT 1 FROM public.proposed_grades g
                WHERE g.submission_id = wanted AND g.status <> 'rejected'
            ) AND NOT EXISTS (
                SELECT 1 FROM public.manual_queue q
                WHERE q.submission_id = wanted AND q.resolved_at IS NULL
            ){extra};
        $$;
    """)


def _store_parsed(value: str) -> None:
    op.execute(f"""
        CREATE OR REPLACE FUNCTION public.store_parsed_submission(
            wanted uuid, digest text, contents text
        )
        RETURNS boolean
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
            WITH changed AS (
                UPDATE public.submissions s
                SET extracted_text = {value}
                FROM public.assignments a
                WHERE s.id = wanted AND s.assignment_id = a.id AND s.sha256 = digest
                  AND current_setting('rubrica.actor_kind', true) = 'system'
                  AND a.course_id = NULLIF(current_setting('rubrica.course_id', true), '')::uuid
                RETURNING 1
            )
            SELECT EXISTS (SELECT 1 FROM changed);
        $$;
    """)


def _accept_keys(after: str) -> None:
    op.execute(f"""
        CREATE OR REPLACE FUNCTION public.release_accept_answer_keys(wanted_assignment uuid)
        RETURNS integer LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
            WITH accepted AS (
                UPDATE public.answer_keys k SET status = 'approved', approved_by = {_USER}
                FROM public.assignments a
                WHERE k.assignment_id = wanted_assignment AND a.id = k.assignment_id
                  AND k.status = 'draft' AND a.course_id = {_COURSE} AND {_ACTOR} = 'instructor'
                  AND EXISTS (
                      SELECT 1 FROM public.enrollments e
                      WHERE e.course_id = a.course_id AND e.user_id = {_USER}
                        AND e.role = 'instructor'
                  )
                RETURNING k.id
            ){after}
            SELECT count(*)::integer FROM accepted;
        $$;
    """)


def upgrade() -> None:
    op.add_column(
        "materials",
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    for signature, (roles, sql) in FUNCTIONS.items():
        op.execute(sql)
        op.execute(f"REVOKE ALL ON FUNCTION public.{signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION public.{signature} TO {roles}")
    _needs_grade("""
            AND NOT EXISTS (
                SELECT 1 FROM public.submissions s
                WHERE s.id = wanted AND s.file_ref IS NOT NULL AND s.extracted_text IS NULL
            )""")
    _store_parsed(r"concat_ws(E'\n\n', NULLIF(btrim(s.body_text), ''), contents)")
    # The accepted key replaces every older version.
    _accept_keys(""", replaced AS (
                DELETE FROM public.answer_keys k
                WHERE k.assignment_id = wanted_assignment AND k.status = 'approved'
                  AND EXISTS (SELECT 1 FROM accepted)
            )""")


def downgrade() -> None:
    _accept_keys("")
    _store_parsed("contents")
    _needs_grade("")
    for signature in reversed(FUNCTIONS):
        op.execute(f"DROP FUNCTION public.{signature}")
    op.drop_column("materials", "created_at")
