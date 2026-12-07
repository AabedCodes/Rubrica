"""The operators' kill switch for every agent in every course (E10, C30).

Use scripts/kill_switch.py, which runs this in the one-off `migrate` container: only the
owner role can change the global row (migration 0016).
"""

import argparse
import sys
from datetime import UTC, datetime

from sqlalchemy import select, update

from backend.common import audit
from backend.db.models import CapabilityToken, CourseControl
from backend.db.session import OWNER_ROLE, _create_engine

_GLOBAL = CourseControl.course_id.is_(None)


def switch(conn, reason: str | None) -> int:
    """Stop everything for `reason`, or allow agents again with None. Returns tokens revoked."""
    on, now = reason is not None, datetime.now(UTC)
    changed = conn.execute(
        update(CourseControl.__table__)
        .where(_GLOBAL)
        .values(agents_paused=on, paused_by=None, paused_at=now if on else None, reason=reason)
    ).rowcount
    if changed != 1:
        raise RuntimeError("the global course_controls row is missing")
    revoked = 0
    if on:
        table = CapabilityToken.__table__
        revoked = conn.execute(
            update(table).where(table.c.revoked_at.is_(None)).values(revoked_at=now)
        ).rowcount
    audit.append(
        conn,
        actor_kind="system",
        actor_id="operator",
        action="kill_switch_on" if on else "kill_switch_off",
        decision="allowed",
        args={"reason": reason} if on else {},
        result_summary={"revoked": revoked},
    )
    return revoked


def status(conn) -> str:
    row = conn.execute(
        select(CourseControl.agents_paused, CourseControl.paused_at, CourseControl.reason).where(
            _GLOBAL
        )
    ).one()
    if not row.agents_paused:
        return "Kill switch is OFF. Courses paused by their instructors stay paused."
    return f"Kill switch is ON since {row.paused_at:%Y-%m-%d %H:%M} UTC: {row.reason}"


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Stop every AI agent, or allow them again.")
    parser.add_argument("action", choices=["on", "off", "status"])
    parser.add_argument("--reason", default="", help='required with "on"')
    args = parser.parse_args(argv)
    if args.action == "on" and not args.reason.strip():
        parser.error('"on" needs --reason "<why>"')
    return args


def main() -> int:
    args = parse()
    engine = _create_engine(OWNER_ROLE, "db_owner_password")
    try:
        with engine.begin() as conn:
            if args.action == "on":
                print(f"Revoked {switch(conn, args.reason.strip())} agent tokens.")
            elif args.action == "off":
                switch(conn, None)
            print(status(conn))
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
