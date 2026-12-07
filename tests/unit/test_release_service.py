"""The release service's key stays away from the agents (C7; C05; process 7)."""

from pathlib import Path

import yaml
from starlette.testclient import TestClient

from backend.release import service

KEY = b"CANARY-T19-c7e5"
COMPOSE = Path(__file__).parents[2] / "deploy" / "docker-compose.yml"
ACTIONS = (
    "release-grades",
    "decide-grade-change",
    "record-manual-grade",
    "accept-answer-keys",
    "accept-draft",
    "publish-assignment",
    "publish-material",
)


def test_c05_every_release_action_needs_the_service_key():
    app = service.create_app(KEY)
    paths = {r.path for r in app.routes if r.path.startswith("/internal/")}
    assert paths == {f"/internal/{a}" for a in ACTIONS}
    client = TestClient(app)
    for path in paths:
        assert client.post(path, json={}).status_code == 401
        reply = client.post(
            path, json={"x": "CANARY-C33-c7f6"}, headers={"X-Service-Auth": KEY.decode()}
        )
        assert (reply.status_code, reply.json()) == (400, {"error": "invalid_request"})


def test_c05_only_web_and_release_hold_the_release_key():
    services = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]
    holders = {n for n, s in services.items() if "service_auth_release" in s.get("secrets", [])}
    assert holders == {"web", "release"}
    for name in ("chat-agent", "instructor-agent"):
        assert set(services[name]["secrets"]) == {"service_auth_web", "llm_api_key"}
