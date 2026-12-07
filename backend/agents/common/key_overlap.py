"""Answer-key overlap check (C23), shared by the grader's feedback flag (C36) and the
chat agent's reply check (C6).

Text is normalised (case-folded, punctuation dropped, whitespace collapsed) and cut into
word n-grams ("shingles"). A text overlaps a key when they share any shingle.

SHINGLE_WORDS = 8 is the plan's starting value: long enough that ordinary course
vocabulary doesn't trigger it. Keys shorter than that are not checked here, because a
short phrase can appear in honest feedback. This catches copying, not paraphrase: a
reworded key passes (the M1 gap statement for T-01).
"""

import re
from collections.abc import Iterable

SHINGLE_WORDS = 8
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def words(text: str) -> list[str]:
    return _WORD.findall(text.casefold())


def shingles(text: str, n: int = SHINGLE_WORDS) -> set[tuple[str, ...]]:
    w = words(text)
    return {tuple(w[i : i + n]) for i in range(len(w) - n + 1)}


def overlaps(text: str, keys: Iterable[str], n: int = SHINGLE_WORDS) -> bool:
    found = shingles(text, n)
    return bool(found) and any(found & shingles(k, n) for k in keys)
