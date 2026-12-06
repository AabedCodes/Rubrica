"""Create TOTP secrets for demo instructors and show each one once (E4, C27).

`make totp` sets up every instructor who has none; `make totp EMAIL=<address>` replaces one.
Runs in the one-off `migrate` container, because rubrica_web can't write to `users`.
The output is a credential: add it to an authenticator app and don't save it.
"""

import sys

import pyotp
from sqlalchemy import select, update

from backend.db.models import User
from backend.db.session import OWNER_ROLE, _create_engine
from backend.identity.totp import encrypt_secret


def setup(conn, email: str | None = None) -> dict[str, str]:
    """Store new secrets; return {email: secret}."""
    table = User.__table__
    wanted = select(table.c.id, table.c.email).where(table.c.role == "instructor")
    wanted = wanted.where(table.c.email == email if email else table.c.totp_secret_enc.is_(None))
    created = {}
    for user_id, address in conn.execute(wanted.order_by(table.c.email)).all():
        secret = pyotp.random_base32()
        conn.execute(
            update(table)
            .where(table.c.id == user_id)
            .values(totp_secret_enc=encrypt_secret(user_id, secret))
        )
        created[address] = secret
    return created


def main() -> int:
    email = sys.argv[1] if len(sys.argv) > 1 else None
    engine = _create_engine(OWNER_ROLE, "db_owner_password")
    try:
        with engine.begin() as conn:
            created = setup(conn, email)
    finally:
        engine.dispose()
    if not created:
        print("No instructor needs a TOTP secret. To replace one: make totp EMAIL=<address>")
        return 1 if email else 0
    print("Add each key to an authenticator app now. It is not shown again.")
    for address, secret in created.items():
        print(f"  {address}  {secret}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
