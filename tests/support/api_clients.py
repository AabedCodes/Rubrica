"""Web API clients for tests: real sign-in, TOTP and CSRF against the app in-process (E4).

    client = make_client(rubrica_db, "alice")        # signed in as a seeded user
    anonymous = make_client(rubrica_db)
    client.post("/auth/logout").status

Paths are relative to /api. Calls the ASGI app directly, so no HTTP client package is needed.
"""

from __future__ import annotations

import asyncio
import json as jsonlib
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from secrets import token_urlsafe
from typing import Any
from uuid import UUID

import pyotp
from cryptography.fernet import Fernet
from sqlalchemy import select, update

from backend.app.main import create_app
from backend.db.models import User
from backend.identity import limits, sessions, totp
from backend.identity.passwords import hash_password

PASSWORD = token_urlsafe(12)  # new each run; synthetic users only
_FERNET = Fernet(Fernet.generate_key())


@dataclass
class Reply:
    status: int
    headers: list[tuple[str, str]]
    body: bytes

    @property
    def json(self) -> Any:
        return jsonlib.loads(self.body)

    @property
    def error(self) -> str | None:
        return self.json["error"] if self.status >= 400 else None

    def header(self, name: str) -> str | None:
        return next((v for k, v in self.headers if k == name.lower()), None)

    @property
    def set_cookies(self) -> dict[str, str]:
        """Cookie name -> the whole Set-Cookie line."""
        return {v.split("=", 1)[0]: v for k, v in self.headers if k == "set-cookie"}


@dataclass
class Client:
    world: Any
    app: Any
    ip: str = "192.0.2.10"
    cookies: dict[str, str] = field(default_factory=dict)
    totp_secret: str = ""

    def request(
        self,
        method: str,
        path: str,
        json: Any = None,
        *,
        csrf: str | None = None,
        raw=False,
        form: dict | None = None,
    ) -> Reply:
        """`csrf=None` fetches a valid token for state-changing requests; "" sends none. A bytes
        value in `form` is sent as a PDF file; a (name, content type, bytes) tuple as that file."""
        headers = {"host": "localhost", "x-forwarded-for": self.ip}
        if method not in ("GET", "HEAD") and csrf is None:
            csrf = self.get("/auth/csrf").json["csrf_token"]
        if csrf:
            headers["x-csrf-token"] = csrf
        if self.cookies:
            headers["cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        body = b""
        if json is not None:
            body, headers["content-type"] = jsonlib.dumps(json).encode(), "application/json"
        if form is not None:
            body, headers["content-type"] = _multipart(form)
        if body:
            headers["content-length"] = str(len(body))
        self.world._patch.setenv("DB_ROLE", "rubrica_web")
        reply = asyncio.run(_call(self.app, method, path if raw else f"/api{path}", headers, body))
        for line in (v for k, v in reply.headers if k == "set-cookie"):
            for name, morsel in SimpleCookie(line).items():
                if morsel["max-age"] == "0":
                    self.cookies.pop(name, None)
                else:
                    self.cookies[name] = morsel.value
        return reply

    def get(self, path: str, **kwargs) -> Reply:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, json: Any = None, **kwargs) -> Reply:
        return self.request("POST", path, json, **kwargs)

    def login(self, name: str, password: str = PASSWORD, **kwargs) -> Reply:
        return self.post(
            "/auth/login", {"email": f"{name}@example.edu", "password": password}, **kwargs
        )

    def code(self) -> str:
        """The current TOTP code. Forgets used codes, so tests don't wait 30 seconds."""
        totp._last_step.clear()
        return pyotp.TOTP(self.totp_secret).now()

    def reauth(self) -> Reply:
        return self.post("/auth/reauth", {"code": self.code()})


def _multipart(form: dict) -> tuple[bytes, str]:
    parts = []
    for name, value in form.items():
        head = f'Content-Disposition: form-data; name="{name}"'
        if isinstance(value, tuple):  # (file name, content type, bytes)
            filename, kind, value = value
            head += f'; filename="{filename}"\r\nContent-Type: {kind}'
        elif isinstance(value, bytes):
            head += '; filename="x.pdf"\r\nContent-Type: application/pdf'
        else:
            value = value.encode()
        parts.append(b"--XX\r\n" + head.encode() + b"\r\n\r\n" + value + b"\r\n")
    return b"".join(parts) + b"--XX--\r\n", "multipart/form-data; boundary=XX"


async def _call(app, method: str, path: str, headers: dict[str, str], body: bytes) -> Reply:
    path, _, query = path.partition("?")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": query.encode(),
        "root_path": "",
        "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
        "client": ("127.0.0.1", 1),
        "server": ("localhost", 8080),
    }
    sent: list[dict] = []
    pending = [{"type": "http.request", "body": body, "more_body": False}]

    async def receive():
        if pending:
            return pending.pop()
        await asyncio.Event().wait()  # the client stays connected

    async def send(message):
        sent.append(message)

    await app(scope, receive, send)
    start = next(m for m in sent if m["type"] == "http.response.start")
    return Reply(
        start["status"],
        [(k.decode().lower(), v.decode()) for k, v in start["headers"]],
        b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body"),
    )


def _credentials(world, name: str) -> tuple[str, str]:
    """Give a seeded user the test password (and instructors a TOTP secret); return the role."""
    user_id: UUID = world.ids[name]
    secret = pyotp.random_base32()
    table = User.__table__
    with world.owner.begin() as conn:
        role = conn.scalar(select(table.c.role).where(table.c.id == user_id))
        conn.execute(
            update(table)
            .where(table.c.id == user_id)
            .values(
                password_hash=hash_password(PASSWORD),
                totp_secret_enc=(
                    totp.encrypt_secret(user_id, secret) if role == "instructor" else None
                ),
            )
        )
    return role, secret


def make_client(world, name: str | None = None, *, sign_in: bool = True, app=None) -> Client:
    """A client with fresh rate limits. `name` is a user in the rubrica_db fixture;
    sign_in=False only prepares that user's password and TOTP secret."""
    world._patch.setattr(sessions, "_secret", lambda: b"CANARY-T19-e4b2")
    world._patch.setattr(totp, "_fernet", lambda: _FERNET)
    for window in vars(limits).values():
        if isinstance(window, limits.FixedWindow):
            window._windows.clear()
    client = Client(world, app or create_app())
    if name is None:
        return client
    role, client.totp_secret = _credentials(world, name)
    if sign_in:
        assert client.login(name).status == 200
        if role == "instructor":
            assert client.post("/auth/totp", {"code": client.code()}).status == 204
    return client
