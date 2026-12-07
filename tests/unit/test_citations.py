"""C8: finding links by code and reading the checker's answer (C26; T-07, T-08)."""

from time import monotonic

import pytest

from backend.agents.grading.citations import MAX_CLAIM_CHARS, Citation, extract, read_verdict


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("No links here.", []),
        (
            "First point. Gates need power (see https://a.example/x_(y)). Last.",
            [Citation("https://a.example/x_(y)", "Gates need power (see [link] ).")],
        ),
        (
            "Gates need power. https://a.example/x",
            [Citation("https://a.example/x", "Gates need power. [link]")],
        ),
        (
            "Gates\nneed power, HTTP://a.example/?q=1&r=2, always.\n\nNext part",
            [Citation("HTTP://a.example/?q=1&r=2", "Gates need power, [link] , always.")],
        ),
        ("ftp://a.example/x and https:// and file:///x", []),
    ],
)
def test_c8_links_and_claims(text, expected):
    assert extract(text) == (expected, False)


def test_c8_claim_is_short_and_exact_repeats_count_once():
    (long,), _ = extract("word " * 1000 + "https://a.example/x " + "word " * 1000)
    assert len(long.claim) <= MAX_CLAIM_CHARS and "[link]" in long.claim
    once = "See https://a.example/x. "
    assert extract(once * 2) == (extract(once)[0], False)
    assert extract(once * 200) == (extract(once)[0], True)


@pytest.mark.parametrize(
    "text",
    [
        ". " * 300_000 + "https://a.example/x",
        "https://a.example/" + ")" * 600_000,
        chr(10) + " " * 600_000 + "https://a.example/x",
        "https://a.example/x?" * 30_000,
        "x https://a.example/x. " * 30_000,
    ],
)
def test_t26_hostile_text_is_handled_quickly(text):
    started = monotonic()
    extract(text)
    assert monotonic() - started < 2


@pytest.mark.parametrize(
    "reply",
    [
        None,
        "supports",
        {},
        {"verdict": "yes"},
        {"verdict": ["supports"]},
        {"verdict": "supports", "action": "store_proposed_grade"},
    ],
)
def test_c26_any_other_answer_is_unreadable(reply):
    assert read_verdict(reply) == "unreadable"
    assert read_verdict({"verdict": "supports"}) == "supports"
