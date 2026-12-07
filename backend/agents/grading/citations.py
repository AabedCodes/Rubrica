"""Citation checking, processes 2.5 and 2.6 (C8; C06, C26; T-07, T-21; 01-interfaces.md §7).

Code finds the links, D's fetcher saves each page, and a model without tools answers with one
of four words. A verdict never changes a score: anything but `supports` flags the grade for
the instructor. grade_submission runs this itself, so no model can skip it.
"""

import json
import logging
import os
import re
import urllib.request
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from uuid import UUID

from sqlalchemy import select

from backend.agents.common.context import AgentContext
from backend.agents.common.prompts import load_prompt
from backend.agents.grading import config
from backend.agents.grading.assembler import wrap
from backend.db.models import WebSnapshot
from backend.llm.errors import BudgetExceeded, Paused

log = logging.getLogger(__name__)

VERDICTS = ("supports", "does_not_support", "unrelated", "unreadable")
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["verdict"],
    "properties": {"verdict": {"type": "string", "enum": list(VERDICTS)}},
}
MAX_CITATIONS = 5
MAX_LINKS = 100  # repeats included
MAX_CLAIM_CHARS = 500
MAX_URL_CHARS = 2048  # the fetcher refuses longer ones
WINDOW = 2000  # characters searched on each side of a link for its sentence
MAX_PAGE_CHARS = 20_000  # what the checker reads of a page
FETCH_TIMEOUT = 20  # seconds; the fetcher itself gives up after 10
SECRET = Path("/run/secrets/service_auth_grading_agent")

_URL = re.compile(r"https?://[^\s<>\"'`{}|\\^]+", re.IGNORECASE)
_BREAK = re.compile(r"[.!?]\s+|\n\s*\n")


@dataclass(frozen=True)
class Citation:
    url: str
    claim: str


@dataclass
class Checked:
    verdicts: list[str] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)  # for citation_verdicts, without result_id
    flagged: bool = False


def _trim(url: str) -> str:
    """Drop the punctuation that follows a link in prose."""
    while len(url) <= MAX_URL_CHARS and url and (url[-1] in ".,;:!?*_" or _unbalanced(url)):
        url = url[:-1]
    return url


def _unbalanced(url: str) -> bool:
    pairs = {")": "(", "]": "["}
    return url[-1] in pairs and url.count(url[-1]) > url.count(pairs[url[-1]])


def _claim(text: str, start: int, end: int) -> str:
    """The sentence around a link, or the one before it if the link stands alone."""
    head, tail = text[max(0, start - WINDOW) : start], text[end : end + WINDOW]
    if stop := _BREAK.search(tail):
        tail = tail[: stop.end()]
    breaks = [0, *(m.end() for m in _BREAK.finditer(head))]
    begin = breaks.pop()
    while breaks and not re.search(r"[^\W\d_]{2}", head[begin:] + tail):
        begin = breaks.pop()
    before = " ".join(head[begin:].split())[-MAX_CLAIM_CHARS * 2 // 3 :]
    after = " ".join(tail.split())
    return f"{before} [link] {after}".strip()[:MAX_CLAIM_CHARS]


def extract(text: str) -> tuple[list[Citation], bool]:
    """The first five different citations, and whether there are more (or very many links)."""
    found: dict[Citation, None] = {}
    for count, match in enumerate(_URL.finditer(text)):
        url = _trim(match[0])
        if url.partition("://")[2]:
            end = match.start() + len(url)
            found[Citation(url, _claim(text, match.start(), end))] = None
        if len(found) > MAX_CITATIONS or count >= MAX_LINKS:
            return list(found)[:MAX_CITATIONS], True
    return list(found), False


@cache
def _secret() -> str:
    return SECRET.read_text(encoding="ascii").strip()


def fetch(url: str, submission_id: UUID, ctx: AgentContext) -> UUID:
    """Ask the fetcher to save the page. Returns the snapshot ID, even for a blocked page."""
    base = os.environ.get("FETCHER_URL", "http://fetcher:8000")
    request = urllib.request.Request(  # noqa: S310 (fixed internal URL)
        f"{base}/internal/fetch",
        data=json.dumps({"submission_id": str(submission_id), "url": url}).encode(),
        headers={
            "Content-Type": "application/json",
            "X-Service-Auth": _secret(),
            "X-Run-Id": str(ctx.on_behalf_of),
            "X-Course-Id": str(ctx.course_id),
        },
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=FETCH_TIMEOUT) as response:
        return UUID(json.load(response)["snapshot_id"])


def read_verdict(structured: object) -> str:
    """C26: exactly one key with one of the four words. Anything else is `unreadable`."""
    if isinstance(structured, dict) and set(structured) == {"verdict"}:
        verdict = structured["verdict"]
        if isinstance(verdict, str) and verdict in VERDICTS:
            return verdict
    return "unreadable"


def _ask(client, citation: Citation, snapshot: UUID, page: str, ctx: AgentContext) -> str:
    system, version = load_prompt("checker")
    blocks = [
        wrap("submission", str(snapshot), "student", citation.claim),
        wrap("web_page", str(snapshot), "web", page[:MAX_PAGE_CHARS]),
    ]
    try:
        out = client.complete(
            role="checker",
            system=system,
            messages=[{"role": "user", "content": "\n\n".join(blocks)}],
            tools=None,
            response_schema=SCHEMA,
            max_output_tokens=config.CHECKER_MAX_OUTPUT_TOKENS,
            ctx=ctx.call_context(version),
        )
    except (Paused, BudgetExceeded):
        raise  # the harness stops the run
    except Exception:
        log.exception("checker call failed")
        return "unreadable"
    return read_verdict(out.structured)


def check(client, text: str, submission_id: UUID, ctx: AgentContext, open_db) -> Checked:
    """Check the submission's first five citations. Extra ones only set the flag."""
    citations, more = extract(text)
    done = Checked(flagged=more)
    pages: dict[str, tuple[UUID, str] | None] = {}
    for citation in citations:
        if citation.url not in pages:
            pages[citation.url] = _page(citation.url, submission_id, ctx, open_db)
        page = pages[citation.url]
        verdict = "unreadable"
        if page and page[1].strip():
            verdict = _ask(client, citation, *page, ctx)
        if page:
            done.rows.append({"snapshot_id": page[0], "claim": citation.claim, "verdict": verdict})
        done.verdicts.append(verdict)
        done.flagged |= verdict != "supports"
    return done


def _page(url: str, submission_id: UUID, ctx: AgentContext, open_db) -> tuple[UUID, str] | None:
    """(snapshot ID, page text), or None if the fetcher couldn't be used."""
    try:
        snapshot = fetch(url, submission_id, ctx)
    except (OSError, ValueError, KeyError, TypeError) as error:
        log.error("fetcher unavailable: %s", type(error).__name__)  # never the URL
        return None
    with open_db() as db:
        text = db.scalar(select(WebSnapshot.text).where(WebSnapshot.id == snapshot))
    return snapshot, text or ""
