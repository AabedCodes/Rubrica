"""The grading agent's HTTP front: web only, one run at a time (C5; process 1 -> 2)."""

from threading import Event
from uuid import uuid4

from starlette.testclient import TestClient

from backend.agents.grading import service

KEY = b"CANARY-T19-c5b9"


def test_c5_runs_need_the_service_key_and_go_one_at_a_time(monkeypatch):
    started, finish = Event(), Event()

    def slow(_job, _token):
        started.set()
        finish.wait(10)
        raise RuntimeError("the lock is released even then")

    monkeypatch.setattr(service, "execute", slow)
    client = TestClient(service.create_app(KEY))
    body = {k: str(uuid4()) for k in ("run_id", "course_id", "assignment_id")} | {"token": "t"}
    headers = {"X-Service-Auth": KEY.decode()}
    assert client.post("/runs", json=body).status_code == 401
    assert client.post("/runs", json=body, headers=headers).status_code == 202
    assert started.wait(10)
    assert client.post("/runs", json=body, headers=headers).status_code == 429
    finish.set()
    assert service._busy.acquire(timeout=10)
    service._busy.release()
