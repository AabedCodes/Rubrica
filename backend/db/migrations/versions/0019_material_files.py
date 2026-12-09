"""Course members can open published material as the uploaded PDF (D6; C04, C29; T-27).

Until now only instructors saw material, as extracted text for review (C04); students
reached it only through the chat agent. These two functions let a course's students list and
open *published* material, the way an LMS shows slides. Instructors see everything, pending
included. As in 0018, rubrica_web gets no table rights, only SECURITY DEFINER functions that
re-check enrollment.

- course_library(): the course's material the calling member may see.
- viewable_material(id): the course, title and SHA-256 of one material, if the caller may open
  it. The route compares the file on disk with that hash before serving it, so a file that
  was swapped on the volume isn't shown.

Revision ID: 0019
Revises: 0018
"""

# Function DDL interpolates only static SQL fragments defined in this revision.
# ruff: noqa: S608
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

_ACTOR = "current_setting('rubrica.actor_kind', true)"
_USER = "NULLIF(current_setting('rubrica.user_id', true), '')::uuid"
_COURSE = "NULLIF(current_setting('rubrica.course_id', true), '')::uuid"
_MEMBER = "public.context_course_member()"
_SQL = "STABLE SECURITY DEFINER SET search_path = pg_catalog"
_SHOWN = f"({_ACTOR} = 'instructor' OR m.status = 'published')"

FUNCTIONS = {
    "course_library()": f"""
        CREATE FUNCTION public.course_library()
        RETURNS jsonb LANGUAGE sql {_SQL} AS $$
            SELECT COALESCE(jsonb_agg(jsonb_build_object(
                'id', m.id, 'title', m.title, 'source_kind', m.source_kind, 'status', m.status,
                'uploaded_at', m.created_at
            ) ORDER BY m.title, m.id), '[]'::jsonb)
            FROM public.materials m
            WHERE m.course_id = {_COURSE} AND {_MEMBER} AND {_SHOWN};
        $$;
    """,
    "viewable_material(uuid)": f"""
        CREATE FUNCTION public.viewable_material(wanted uuid)
        RETURNS jsonb LANGUAGE sql {_SQL} AS $$
            SELECT jsonb_build_object(
                'course_id', m.course_id, 'title', m.title, 'sha256', m.sha256
            )
            FROM public.materials m
            JOIN public.enrollments e
              ON e.course_id = m.course_id AND e.user_id = {_USER} AND e.role = {_ACTOR}
            WHERE m.id = wanted AND {_SHOWN};
        $$;
    """,
}


def upgrade() -> None:
    for signature, sql in FUNCTIONS.items():
        op.execute(sql)
        op.execute(f"REVOKE ALL ON FUNCTION public.{signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION public.{signature} TO rubrica_web")


def downgrade() -> None:
    for signature in reversed(FUNCTIONS):
        op.execute(f"DROP FUNCTION public.{signature}")
