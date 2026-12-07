"""The chat agent's HTTP front accepts only the web app (C6; process 1 -> 3)."""

import pytest
from starlette.testclient import TestClient

from backend.agents.chat import service

KEY = b"CANARY-T19-c6b8"


def test_chat_service_needs_the_service_key_and_never_echoes_input():
    client = TestClient(service.create_app(KEY))
    assert client.get("/healthz").status_code == 200
    for headers in ({}, {"X-Service-Auth": "wrong"}):
        assert client.post("/turn", json={}, headers=headers).status_code == 401
    reply = client.post(
        "/turn", json={"message": "CANARY-C33-c6d1"}, headers={"X-Service-Auth": KEY.decode()}
    )
    assert (reply.status_code, reply.json()) == (400, {"error": "invalid_request"})


def test_chat_service_refuses_an_empty_key():
    with pytest.raises(ValueError, match="empty"):
        service.create_app(b"")
