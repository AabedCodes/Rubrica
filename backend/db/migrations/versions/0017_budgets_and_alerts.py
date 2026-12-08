"""Daily model budget per course, and the first alerts (E9; C10, C11, C31; T-25).

- course_budgets counts tokens per course and UTC day. No runtime role can read or write the
  table; they reserve and settle through functions tied to their own course context, so a
  fooled agent can't raise the limit.
- Alerts: 80% and 100% of the budget once a day each, and one for every audit row whose
  reason_code is in ALERT_REASONS.

Revision ID: 0017
Revises: 0016
"""

# Function DDL interpolates only static SQL fragments defined in this revision.
# ruff: noqa: S608
import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

DAILY_TOKENS = 1_000_000
ALERT_REASONS = "('answer_key_overlap', 'tool_list_changed')"

_ACTOR = "current_setting('rubrica.actor_kind', true)"
_COURSE = "NULLIF(current_setting('rubrica.course_id', true), '')::uuid"
_RUN = "NULLIF(current_setting('rubrica.run_id', true), '')::uuid"
_TODAY = "(now() AT TIME ZONE 'UTC')::date"
# A member of the context course, or a grading run in it.
_CALLER = f"""(
    ({_ACTOR} IN ('student', 'instructor') AND public.context_course_member())
    OR ({_ACTOR} = 'grading_run' AND EXISTS (
        SELECT 1 FROM public.grading_runs r JOIN public.assignments a ON a.id = r.assignment_id
        WHERE r.id = {_RUN} AND a.course_id = {_COURSE}
    ))
)"""

FUNCTIONS = {
    # Not granted to any runtime role.
    "budget_alert(uuid, integer)": (
        "",
        f"""
        CREATE FUNCTION public.budget_alert(course uuid, percent integer)
        RETURNS void LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS $$
            WITH first AS (
                UPDATE public.course_budgets b SET alerted = percent
                WHERE b.course_id = course AND b.day = {_TODAY} AND b.alerted < percent
                RETURNING b.used, b.daily_limit
            )
            INSERT INTO public.alerts (id, rule, severity, course_id, details)
            SELECT gen_random_uuid(), 'budget_' || percent,
                   CASE WHEN percent >= 100 THEN 'high' ELSE 'medium' END, course,
                   jsonb_build_object('used_tokens', used, 'daily_limit', daily_limit)
            FROM first;
        $$;
        """,
    ),
    # False when the course's budget for today can't hold `amount` more tokens.
    "reserve_budget(integer)": (
        "rubrica_web, rubrica_grading",
        f"""
        CREATE FUNCTION public.reserve_budget(amount integer)
        RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog
        AS $$
        BEGIN
            IF amount <= 0 OR NOT {_CALLER} THEN RETURN false; END IF;
            INSERT INTO public.course_budgets (course_id, day) VALUES ({_COURSE}, {_TODAY})
            ON CONFLICT DO NOTHING;
            UPDATE public.course_budgets SET used = used + amount
            WHERE course_id = {_COURSE} AND day = {_TODAY} AND used + amount <= daily_limit;
            IF FOUND THEN RETURN true; END IF;
            PERFORM public.budget_alert({_COURSE}, 100);
            RETURN false;
        END $$;
        """,
    ),
    # Replace a reservation with the tokens really used.
    "settle_budget(integer, integer)": (
        "rubrica_web, rubrica_grading",
        f"""
        CREATE FUNCTION public.settle_budget(reserved integer, spent integer)
        RETURNS void LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog
        AS $$
        DECLARE share numeric;
        BEGIN
            IF reserved < 0 OR spent < 0 OR NOT {_CALLER} THEN RETURN; END IF;
            UPDATE public.course_budgets SET used = greatest(0, used - reserved + spent)
            WHERE course_id = {_COURSE} AND day = {_TODAY}
            RETURNING used::numeric / daily_limit INTO share;
            IF share >= 1 THEN PERFORM public.budget_alert({_COURSE}, 100);
            ELSIF share >= 0.8 THEN PERFORM public.budget_alert({_COURSE}, 80);
            END IF;
        END $$;
        """,
    ),
    "alert_on_audit()": (
        "",
        """
        CREATE FUNCTION public.alert_on_audit()
        RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
        BEGIN
            INSERT INTO public.alerts (id, rule, severity, course_id, details)
            VALUES (gen_random_uuid(), NEW.reason_code, 'high', NEW.course_id,
                    jsonb_build_object('audit_id', NEW.id, 'actor_id', NEW.actor_id));
            RETURN NULL;
        END $$;
        """,
    ),
}


def upgrade() -> None:
    op.create_table(
        "course_budgets",
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("used", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("daily_limit", sa.BigInteger(), server_default=str(DAILY_TOKENS), nullable=False),
        sa.Column("alerted", sa.Integer(), server_default="0", nullable=False),
        sa.CheckConstraint("daily_limit > 0", name=op.f("ck_course_budgets_positive_limit")),
        sa.ForeignKeyConstraint(
            ["course_id"], ["courses.id"], name=op.f("fk_course_budgets_course_id")
        ),
        sa.PrimaryKeyConstraint("course_id", "day", name=op.f("pk_course_budgets")),
    )
    op.execute("REVOKE ALL ON course_budgets FROM PUBLIC")
    op.execute("ALTER TABLE course_budgets ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE course_budgets FORCE ROW LEVEL SECURITY")
    for signature, (roles, sql) in FUNCTIONS.items():
        op.execute(sql)
        op.execute(f"REVOKE ALL ON FUNCTION public.{signature} FROM PUBLIC")
        if roles:
            op.execute(f"GRANT EXECUTE ON FUNCTION public.{signature} TO {roles}")
    op.execute(f"""
        CREATE TRIGGER alert_on_audit AFTER INSERT ON audit_log FOR EACH ROW
        WHEN (NEW.reason_code IN {ALERT_REASONS}) EXECUTE FUNCTION public.alert_on_audit()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER alert_on_audit ON audit_log")
    for signature in reversed(FUNCTIONS):
        op.execute(f"DROP FUNCTION public.{signature}")
    op.drop_table("course_budgets")
