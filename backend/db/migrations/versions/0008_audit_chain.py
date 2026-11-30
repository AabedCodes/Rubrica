"""Assign a serialized SHA-256 chain to each audit event (C11)."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("LOCK TABLE audit_log IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        CREATE TABLE public.audit_head (
            singleton boolean PRIMARY KEY CHECK (singleton),
            hash text NOT NULL,
            last_ts timestamptz
        )
    """)
    op.execute("REVOKE ALL ON public.audit_head FROM PUBLIC")
    op.execute("INSERT INTO public.audit_head VALUES (true, repeat('0', 64), NULL)")
    op.execute("""
        CREATE FUNCTION public.audit_event_hash(prior text, event public.audit_log)
        RETURNS text LANGUAGE sql STABLE SET search_path = pg_catalog SET timezone = 'UTC' AS $$
            SELECT encode(sha256(convert_to(
                prior || (to_jsonb(event) - 'prev_hash' - 'hash')::text, 'UTF8'
            )), 'hex');
        $$;
    """)
    # Preserve event fields and migrate the previously caller-supplied chain metadata.
    op.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_log_append_only")
    op.execute("""
        DO $$
        DECLARE
            event public.audit_log%ROWTYPE;
            prior text := repeat('0', 64);
            last_event_at timestamptz;
            next_hash text;
        BEGIN
            FOR event IN SELECT * FROM public.audit_log ORDER BY ts, id LOOP
                next_hash := public.audit_event_hash(prior, event);
                UPDATE public.audit_log SET prev_hash = prior, hash = next_hash WHERE id = event.id;
                prior := next_hash;
                last_event_at := event.ts;
            END LOOP;
            UPDATE public.audit_head SET hash = prior, last_ts = last_event_at WHERE singleton;
        END;
        $$;
    """)
    op.execute("ALTER TABLE audit_log ENABLE TRIGGER audit_log_append_only")
    op.execute("""
        CREATE FUNCTION public.chain_audit_event()
        RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
        DECLARE
            previous text;
            previous_ts timestamptz;
        BEGIN
            SELECT h.hash, h.last_ts INTO STRICT previous, previous_ts
            FROM public.audit_head h WHERE h.singleton FOR UPDATE;
            NEW.ts := greatest(clock_timestamp(), previous_ts + interval '1 microsecond');
            NEW.prev_hash := previous;
            NEW.hash := public.audit_event_hash(previous, NEW);
            UPDATE public.audit_head SET hash = NEW.hash, last_ts = NEW.ts WHERE singleton;
            RETURN NEW;
        END;
        $$;
    """)
    op.execute("REVOKE ALL ON FUNCTION public.chain_audit_event() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER audit_log_chain BEFORE INSERT ON audit_log
        FOR EACH ROW EXECUTE FUNCTION public.chain_audit_event()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_log_chain ON audit_log")
    op.execute("DROP FUNCTION public.chain_audit_event()")
    op.execute("DROP FUNCTION public.audit_event_hash(text,public.audit_log)")
    op.execute("DROP TABLE public.audit_head")
