#!/usr/bin/env python3
"""Stop every AI agent in every course, or allow them again (E10, C30; docs/runbook.md).

Usage:
    python scripts/kill_switch.py on --reason "<why>"
    python scripts/kill_switch.py off
    python scripts/kill_switch.py status

Needs only Python and Docker. Runs backend/identity/kill_switch.py in the one-off `migrate`
container, the only one with the owner's database password.
"""

import subprocess
import sys
from pathlib import Path

COMPOSE = Path(__file__).resolve().parents[1] / "deploy" / "docker-compose.yml"


def command(args: list[str]) -> list[str]:
    run = ["docker", "compose", "-f", str(COMPOSE), "run", "--rm", "-T", "migrate"]
    return [*run, "python", "-m", "backend.identity.kill_switch", *args]


if __name__ == "__main__":
    sys.exit(subprocess.run(command(sys.argv[1:]), check=False).returncode)  # noqa: S603
