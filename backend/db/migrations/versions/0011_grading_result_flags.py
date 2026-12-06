"""Per-attempt flags on grading_results (C36, C5).

quote_not_found and feedback_contains_key_text can only be computed by the grading
agent: the MCP server reads no answer keys with a grading-run token (T-01). The agent
stores them per attempt here and store_proposed_grade merges both attempts' flags into
proposed_grades.flags. Grants are table-level, so no role changes are needed.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "grading_results",
        sa.Column(
            "flags",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("grading_results", "flags")
