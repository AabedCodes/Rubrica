"""The web app's calls to other services (process 1 -> 2, 3, 4, 7), with X-Service-Auth (§2).

`release` has its own secret, service_auth_release, which only web and release hold. The
agents hold service_auth_web to check calls from web, so that key must never open release (C05).
"""

import json
import logging
import urllib.error
import urllib.request
from functools import cache
from pathlib import Path
from uuid import UUID

from backend.app.errors import ApiError
from backend.app.security import Member

log = logging.getLogger("rubrica.web")

SECRETS = Path("/run/secrets")
AGENT_TIMEOUT = 150  # seconds; agents stop starting new steps after 60 (chat: 120)
RELEASE_TIMEOUT = 60
START_TIMEOUT = 15
RELEASE_CODES = frozenset({"invalid_request", "not_found", "reauth_required"})


@cache
def _secret(name: str) -> str:
    return (SECRETS / name).read_text(encoding="ascii").strip()


def _post(url: str, body: dict, secret: str, timeout: int) -> dict:
    request = urllib.request.Request(  # noqa: S310 (fixed internal URLs)
        url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "X-Service-Auth": _secret(secret)},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=timeout) as response:
        return json.load(response)


def ask_agent(service: str, turn: dict) -> dict:
    """`service` is chat-agent or instructor-agent. Raises OSError or ValueError on failure."""
    return _post(f"http://{service}:8000/turn", turn, "service_auth_web", AGENT_TIMEOUT)


def start_run(run_id: UUID, course_id: UUID, assignment_id: UUID, token: str) -> None:
    """Hand a grading run to the grading agent, which works on one run at a time."""
    body = {
        "run_id": str(run_id),
        "course_id": str(course_id),
        "assignment_id": str(assignment_id),
        "token": token,
    }
    try:
        _post("http://grading-agent:8000/runs", body, "service_auth_web", START_TIMEOUT)
    except urllib.error.HTTPError as error:
        error.close()
        log.error("grading agent answered %s", error.code)
        raise ApiError("rate_limited" if error.code == 429 else "internal") from None
    except (OSError, ValueError) as error:
        log.error("grading agent unavailable: %s", type(error).__name__)
        raise ApiError("internal") from None


def release(action: str, member: Member, **fields) -> dict:
    """Ask the release service to act for this instructor, e.g.
    release("decide-grade-change", member, proposal_id=..., accept=True).

    It re-checks the session's re-authentication and the course in the database. A refusal
    is raised as the matching ApiError.
    """
    body = {
        "user_id": member.user.id,
        "course_id": member.course_id,
        "session_id": member.user.session_id,
        **fields,
    }
    body = {k: str(v) if isinstance(v, UUID) else v for k, v in body.items()}
    try:
        url = f"http://release:8000/internal/{action}"
        return _post(url, body, "service_auth_release", RELEASE_TIMEOUT)
    except urllib.error.HTTPError as error:
        with error:
            try:
                code = json.load(error)["error"]
            except (ValueError, KeyError, TypeError):
                code = None
        if code in RELEASE_CODES:
            raise ApiError(code) from None
        log.error("release service answered %s", error.code)
    except (OSError, ValueError) as error:
        log.error("release service unavailable: %s", type(error).__name__)
    raise ApiError("internal")
