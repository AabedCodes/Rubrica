"""Files a student attaches to a chat (C6; C01, C10, C14; T-03, T-15, T-26).

An attachment is read once, kept as text in this process's memory for 30 minutes, and sent
to the chat agent with each turn that names it. The agent receives it inside an <untrusted>
block (C01), like course material: a file that says "ignore your instructions" is something
to read, not something to obey. Nothing is stored in the database; the audit row holds the
file's hash and size only.

PDFs are read by the isolated parser (process 5: no network, no secrets) through the same
parse-in/parse-out volumes the ingestion worker uses, so a malicious PDF never reaches a PDF
library in this process (T-15). Text and Markdown are decoded here: that needs no parser.
"""

import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from uuid import UUID, uuid4

from backend.app.errors import ApiError
from backend.ingestion.exchange import read_result, stage_input

MAX_BYTES = 5_000_000
MAX_CHARS = 30_000  # about 7,500 tokens: room for the material and a long answer (C10)
MAX_PER_TURN = 3
MAX_PER_USER = 10
KEEP_SECONDS = 30 * 60
PARSE_SECONDS = 40  # the parser's own limit is 30 s per file
_INBOX = Path("/data/parse-in")
_OUTBOX = Path("/data/parse-out")


@dataclass(frozen=True)
class Attachment:
    id: UUID
    name: str
    text: str
    truncated: bool
    hidden_characters: int

    def summary(self) -> dict:
        return {
            "attachment_id": str(self.id),
            "name": self.name,
            "characters": len(self.text),
            "truncated": self.truncated,
            "hidden_characters": self.hidden_characters,
        }


Key = tuple[UUID, UUID]  # user, course


class Store:
    def __init__(self) -> None:
        self._lock = Lock()
        self._items: dict[Key, list[tuple[float, Attachment]]] = {}

    def add(self, key: Key, attachment: Attachment) -> None:
        now = time.monotonic()
        with self._lock:
            kept = [(t, a) for t, a in self._items.get(key, []) if t > now]
            self._items[key] = [*kept, (now + KEEP_SECONDS, attachment)][-MAX_PER_USER:]

    def get(self, key: Key, ids: list[UUID]) -> list[Attachment]:
        """The named attachments of this user in this course; anything else is not_found."""
        now = time.monotonic()
        with self._lock:
            mine = {a.id: a for t, a in self._items.get(key, []) if t > now}
        if any(i not in mine for i in ids):
            raise ApiError("not_found")
        return [mine[i] for i in dict.fromkeys(ids)]


store = Store()


def hidden_characters(text: str) -> int:
    """Zero-width, direction and other format characters (Unicode Cf): the usual way to hide
    an instruction from a human reader. The chat shows the count before the file is sent."""
    return sum(1 for c in text if unicodedata.category(c) == "Cf" and c != "﻿")


def clean_name(name: str) -> str:
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    kept = "".join(c for c in base if c.isprintable() and unicodedata.category(c) != "Cf")
    return kept.strip()[:120] or "attachment"


def extract(content_type: str, content: bytes) -> str:
    if content_type in ("text/plain", "text/markdown"):
        try:
            return content.decode("utf-8-sig")
        except UnicodeError:
            raise ApiError("invalid_request") from None
    return _parse_pdf(content)


def _parse_pdf(content: bytes, inbox: Path = _INBOX, outbox: Path = _OUTBOX) -> str:
    job = uuid4()
    try:
        stage_input(inbox, job, "application/pdf", content)
        deadline = time.monotonic() + PARSE_SECONDS
        result = None
        while result is None and time.monotonic() < deadline:
            time.sleep(0.25)
            result = read_result(outbox, job)
    except (OSError, ValueError):
        raise ApiError("internal") from None
    finally:
        (inbox / f"{job}.pdf").unlink(missing_ok=True)
        (outbox / f"{job}.json").unlink(missing_ok=True)
    if result is None:
        raise ApiError("internal")
    text = result.get("text")
    if result.get("error") or not isinstance(text, str) or not text.strip():
        raise ApiError("invalid_request")  # encrypted, scanned, broken or empty
    return text


def make(name: str, text: str) -> Attachment:
    text = text.replace("\x00", "")
    return Attachment(
        id=uuid4(),
        name=clean_name(name),
        text=text[:MAX_CHARS],
        truncated=len(text) > MAX_CHARS,
        hidden_characters=hidden_characters(text),
    )
