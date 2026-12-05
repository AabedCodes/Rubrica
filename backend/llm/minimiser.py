"""Data-minimisation check on outgoing prompts (C12, T-22).

Prompts identify students by submission ID only. assert_clean() turns that rule into a
check that fails loudly: it raises if any roster email, display name or user ID appears
in the text about to be sent to a model.
"""

import json
import re
import time
from collections.abc import Callable, Iterable

from backend.llm.errors import PersonalDataInPrompt

MIN_IDENTIFIER_LENGTH = 4  # shorter roster strings would match ordinary words


class Minimiser:
    def __init__(
        self,
        load_roster: Callable[[], Iterable[str]],
        refresh_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._load_roster = load_roster
        self._refresh_seconds = refresh_seconds
        self._clock = clock
        self._pattern: re.Pattern[str] | None = None
        self._loaded_at: float | None = None

    def _current_pattern(self) -> re.Pattern[str] | None:
        now = self._clock()
        if self._loaded_at is None or now - self._loaded_at >= self._refresh_seconds:
            items = sorted(
                {s.strip() for s in self._load_roster() if len(s.strip()) >= MIN_IDENTIFIER_LENGTH},
                key=len,
                reverse=True,
            )
            # Word boundaries so "Ann Lee" doesn't match inside "Hann Leeds".
            self._pattern = (
                re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, items)) + r")(?!\w)", re.I)
                if items
                else None
            )
            self._loaded_at = now
        return self._pattern

    def assert_clean(self, system: str, messages: list[dict]) -> None:
        pattern = self._current_pattern()
        if pattern is None:
            return
        for text in outgoing_texts(system, messages):
            if pattern.search(text):
                # Never include the match: this message may be logged.
                raise PersonalDataInPrompt("roster identifier found in prompt")


def outgoing_texts(system: str, messages: list[dict]) -> Iterable[str]:
    yield system
    for message in messages:
        content = message.get("content")
        if isinstance(content, str):
            yield content
        for call in message.get("tool_calls") or []:
            args = getattr(call, "arguments", None)
            if args is None and isinstance(call, dict):
                args = call.get("arguments")
            yield json.dumps(args, default=str)


def empty_roster() -> list[str]:
    """Stand-in roster until a database loader is wired in (open item in the C1 worklog)."""
    return []
