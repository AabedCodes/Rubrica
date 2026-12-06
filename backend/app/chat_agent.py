"""The web app's call to the chat agent (process 1 -> 3), with X-Service-Auth (§2)."""

import json
import urllib.request
from functools import cache
from pathlib import Path

URL = "http://chat-agent:8000/turn"
SECRET_PATH = Path("/run/secrets/service_auth_web")
TIMEOUT_SECONDS = 90  # the agent stops starting new steps after 60


@cache
def _service_key() -> str:
    return SECRET_PATH.read_text(encoding="ascii").strip()


def ask(turn: dict) -> dict:
    """Raises OSError or ValueError if the agent can't be reached or answers nonsense."""
    request = urllib.request.Request(  # noqa: S310 (fixed internal URL)
        URL,
        data=json.dumps(turn).encode(),
        headers={"Content-Type": "application/json", "X-Service-Auth": _service_key()},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
        return json.load(response)
