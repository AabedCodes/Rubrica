"""Upload a folder of PDF slides as course material through the real API (D4, C04).

    python scripts/upload_materials.py --course SEC440 ~/slides/*.pdf
    python scripts/upload_materials.py --course OS210 --keep-pending "Part IV" ~/os/slides

Signs in as an instructor, uploads each PDF (the isolated parser extracts the text), waits
for parsing, then publishes it so the course's agents can search it. Publishing needs a
fresh second factor (C28): run the stack with DEMO_SKIP_2FA=1 for a local demo, or pass
--code with a current authenticator code (it lasts five minutes).

The files stay on this machine and in the local database: nothing here is committed, so
real slides never enter the repository (CLAUDE.md, Data). Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

DEMO_PASSWORD = "CANARY-T19-d200-local-demo"  # noqa: S105 (the seed's synthetic fixture)


class Api:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/") + "/api"
        # The app's cookies are Secure (C27); a local stack is plain http on 127.0.0.1, where
        # the standard cookie jar won't send them back, so keep them here.
        self.cookies: dict[str, str] = {}

    def call(self, method: str, path: str, body: bytes | None = None, kind: str | None = None):
        headers = {}
        if method != "GET":  # first: fetching the token may set the CSRF cookie
            headers["X-CSRF-Token"] = self.call("GET", "/auth/csrf")["csrf_token"]
        headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        if kind:
            headers["Content-Type"] = kind
        request = Request(self.base + path, data=body, headers=headers, method=method)  # noqa: S310
        try:
            with urlopen(request, timeout=120) as reply:  # noqa: S310 (the given base URL)
                self._keep(reply.headers.get_all("Set-Cookie") or [])
                raw = reply.read()
        except HTTPError as error:
            raw = error.read()
            code = json.loads(raw or b"{}").get("error", error.code)
            raise SystemExit(f"{method} {path} refused: {code}") from None
        return json.loads(raw) if raw else None

    def _keep(self, set_cookies: list[str]) -> None:
        for header in set_cookies:
            name, _, rest = header.partition("=")
            value = rest.split(";", 1)[0]
            if "max-age=0" in header.lower() or not value:
                self.cookies.pop(name.strip(), None)
            else:
                self.cookies[name.strip()] = value

    def post_json(self, path: str, value: dict):
        return self.call("POST", path, json.dumps(value).encode(), "application/json")

    def upload(self, course_id: str, title: str, kind: str, pdf: Path) -> dict:
        boundary = uuid.uuid4().hex
        parts = []
        for name, value in (("title", title), ("source_kind", kind)):
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
            )
        head = "".join(parts) + (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            f'filename="slides.pdf"\r\nContent-Type: application/pdf\r\n\r\n'
        )
        body = head.encode() + pdf.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        return self.call(
            "POST",
            f"/courses/{course_id}/materials",
            body,
            f"multipart/form-data; boundary={boundary}",
        )


def title_for(path: Path) -> str:
    """'W3L1_Prompt_Injection.pdf' -> 'W3L1 · Prompt Injection'."""
    name = re.sub(r"\s*\(\d+\)$", "", path.stem).replace("_", " ")
    name = re.sub(r"^(W\d+L\d+)\s+", r"\1 · ", name)
    return re.sub(r"\s+", " ", name).strip()[:200]


def pdfs(paths: list[str]) -> list[Path]:
    found = []
    for item in map(Path, paths):
        found += sorted(item.glob("*.pdf")) if item.is_dir() else [item]
    return [p for p in found if p.suffix.lower() == ".pdf"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("paths", nargs="+", help="PDF files or folders of PDFs")
    parser.add_argument("--course", required=True, help="course code, e.g. SEC440")
    parser.add_argument("--base", default="http://127.0.0.1:8080")
    parser.add_argument(
        "--email", action="append", help="instructor(s) to upload as (default: demo + TA)"
    )
    parser.add_argument("--password", default=DEMO_PASSWORD)
    parser.add_argument("--code", help="authenticator code, if 2FA isn't skipped")
    parser.add_argument("--kind", default="instructor", choices=["instructor", "third_party"])
    parser.add_argument(
        "--keep-pending",
        default=[],
        action="append",
        help="leave titles containing this unpublished",
    )
    args = parser.parse_args()

    accounts = []  # uploads are limited per user and hour (E9): take turns
    for email in args.email or ["demo-instructor@example.edu", "demo-ta@example.edu"]:
        api = Api(args.base)
        status = api.post_json("/auth/login", {"email": email, "password": args.password})
        if status["status"] == "totp_required":
            if not args.code:
                return print(f"{email} needs a 2FA code: pass --code.", file=sys.stderr) or 1
            api.post_json("/auth/totp", {"code": args.code})
        if args.code:
            api.post_json("/auth/reauth", {"code": args.code})
        course = next((c for c in api.call("GET", "/courses") if c["code"] == args.course), None)
        if course is not None:
            accounts.append(api)
            course_id = course["id"]
    if not accounts:
        return print(f"No given instructor is in a course {args.course}.", file=sys.stderr) or 1

    existing = {m["title"] for m in accounts[0].call("GET", f"/courses/{course_id}/materials")}
    for number, pdf in enumerate(pdfs(args.paths)):
        api = accounts[number % len(accounts)]
        title = title_for(pdf)
        if title in existing:
            print(f"skip     {title} (already uploaded)")
            continue
        material = api.upload(course_id, title, args.kind, pdf)
        for _ in range(120):  # the parser and embedding run in the background
            listed = api.call("GET", f"/courses/{course_id}/materials")
            state = next(m for m in listed if m["id"] == material["id"])["parse_status"]
            if state != "queued":
                break
            time.sleep(1)
        if state != "parsed":
            print(f"FAILED   {title} ({state}: no text layer?)")
            continue
        if any(part in title for part in args.keep_pending):
            print(f"pending  {title}")
            continue
        api.call("POST", f"/materials/{material['id']}/publish")
        print(f"publish  {title}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
