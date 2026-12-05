"""Instructor CSV export of released grades (D9, C09, T-34).

`GET /assignments/{id}/export.csv` calls `export_grades_csv`. The columns and
the file name are fixed by code; every cell, including the instructor-written
criterion labels in the header and the student display names, goes through
`render_csv`, which neutralises formula prefixes and quotes every cell.
"""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import text

from backend.db import SessionContext, session
from backend.sinks.csv_export import render_csv

_ROLE = "rubrica_web"
FIXED_COLUMNS = ("student_name", "student_email")
TRAILING_COLUMNS = ("total", "max_total", "released_at")


def _number(value: object) -> str:
    """Scores as plain decimals ("2", "2.5"), the same whether stored as JSON or numeric."""
    if value is None or value == "":
        return ""
    return format(Decimal(str(value)).normalize(), "f")


def export_grades_csv(context: SessionContext, assignment_id: UUID) -> tuple[str, str]:
    """Return (file name, CSV text) for the released grades of one assignment.

    Only an instructor enrolled in the assignment's course gets any rows; the
    database functions from migration 0011 check that, not this module alone.
    """
    if context.actor_kind != "instructor" or context.course_id is None:
        raise PermissionError("Instructor course context required")
    with session(_ROLE, context) as db:
        criteria = db.execute(
            text("SELECT * FROM public.export_grade_columns(:id)"), {"id": assignment_id}
        ).all()
        if not criteria:
            raise LookupError("not_found")
        grades = db.execute(
            text("SELECT * FROM public.export_released_grades(:id)"), {"id": assignment_id}
        ).all()
    max_total = sum(c.max_points for c in criteria)
    columns = [*FIXED_COLUMNS, *(c.label for c in criteria), *TRAILING_COLUMNS]
    rows = [
        [
            grade.student_name,
            grade.student_email,
            *(_number((grade.final_scores or {}).get(str(c.criterion_id))) for c in criteria),
            _number(grade.final_total),
            _number(max_total),
            grade.released_at.isoformat(),
        ]
        for grade in grades
    ]
    return f"grades-{assignment_id}.csv", render_csv(columns, rows)
