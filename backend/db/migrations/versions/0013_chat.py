"""Chat: store transcripts and check replies against answer keys (C6; C22, C23, T-01, T-35).

- rubrica_web may insert the signed-in student's own transcripts. Nobody gets SELECT, so no
  service can feed a transcript back to a model.
- reply_overlaps_answer_key(reply) answers yes or no. The web app, the chat agent and student
  tokens still can't read any key. Outside an enrolled caller's course context it answers
  true, so a mistake blocks the reply instead of letting it through.

A reply overlaps when it shares any 8 consecutive words with a key of the course (any
assignment, draft keys included), the same rule as backend.agents.common.key_overlap.
"""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

_USER = "NULLIF(current_setting('rubrica.user_id', true), '')::uuid"
_COURSE = "NULLIF(current_setting('rubrica.course_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("GRANT INSERT ON chat_transcripts TO rubrica_web")
    op.execute(f"""
        CREATE POLICY web_insert_transcript ON chat_transcripts FOR INSERT TO rubrica_web
        WITH CHECK (
            current_setting('rubrica.actor_kind', true) = 'student'
            AND student_id = {_USER} AND course_id = {_COURSE}
            AND public.context_course_member()
        )
    """)
    op.execute("""
        CREATE FUNCTION public.reply_overlaps_answer_key(reply text)
        RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT NOT public.context_course_member() OR EXISTS (
                SELECT 1
                FROM public.answer_keys k
                JOIN public.assignments a ON a.id = k.assignment_id
                CROSS JOIN LATERAL string_to_array(
                    btrim(regexp_replace(lower(k.content), '[^[:alnum:]]+', ' ', 'g')), ' '
                ) AS key(words)
                CROSS JOIN LATERAL generate_series(1, cardinality(key.words) - 7) AS i
                WHERE a.course_id
                      = NULLIF(current_setting('rubrica.course_id', true), '')::uuid
                  AND strpos(
                      ' ' || regexp_replace(lower(reply), '[^[:alnum:]]+', ' ', 'g') || ' ',
                      ' ' || array_to_string(key.words[i:i + 7], ' ') || ' '
                  ) > 0
            );
        $$;
    """)
    op.execute("REVOKE ALL ON FUNCTION public.reply_overlaps_answer_key(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.reply_overlaps_answer_key(text) TO rubrica_web")


def downgrade() -> None:
    op.execute("DROP FUNCTION public.reply_overlaps_answer_key(text)")
    op.execute("DROP POLICY web_insert_transcript ON chat_transcripts")
    op.execute("REVOKE INSERT ON chat_transcripts FROM rubrica_web")
