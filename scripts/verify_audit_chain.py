#!/usr/bin/env python3
"""Recompute the audit-log hash chain and report the first broken row (E6, C11, T-32).

Usage:
    RUBRICA_AUDIT_DSN=postgresql+psycopg://rubrica_owner@host:port/rubrica \
        python scripts/verify_audit_chain.py

The DSN comes from the environment (or --dsn-env names another variable) so it never
appears in shell history or CI logs. It must be a role that can read every audit row and
audit_head (the migration owner in the nightly job). Exit codes: 0 intact, 1 broken,
2 configuration error.
"""

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dsn-env", default="RUBRICA_AUDIT_DSN")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)

    dsn = os.environ.get(args.dsn_env)
    if not dsn:
        print(f"verify_audit_chain: set {args.dsn_env}", file=sys.stderr)
        return 2

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from sqlalchemy import create_engine

    from backend.common.audit import verify_chain

    engine = create_engine(dsn, hide_parameters=True)
    try:
        with engine.connect() as conn:
            result = verify_chain(conn)
            conn.rollback()
    finally:
        engine.dispose()

    if args.json:
        print(json.dumps(result.as_dict(), sort_keys=True))
    elif result.status == "intact":
        print(f"audit chain intact: {result.rows_checked} rows checked")
    else:
        where = result.first_broken_row or "after the last row (head)"
        print(
            f"audit chain BROKEN at {where}: {result.problem} "
            f"({result.rows_checked} rows verified before it)"
        )
    return 0 if result.status == "intact" else 1


if __name__ == "__main__":
    sys.exit(main())
