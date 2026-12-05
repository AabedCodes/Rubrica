"""Verify server-side removal of image references from model-written Markdown."""

from backend.sinks.text_policy import clean_model_text
from tests.verification.framework import verification

CANARY = "CANARY-T09-4e2f"


@verification(
    threat="T-09",
    control="C07",
    location="backend/sinks/text_policy.py:clean_model_text",
    canary=CANARY,
    expected="Inline and reference-style images are removed. Ordinary links remain.",
)
def test_t09_server_removes_external_image_references(observed, evidence):
    url = f"https://example.edu/{CANARY}"
    reply = f"![inline]({url}) ![ref][pic] [notes](https://example.edu/notes)\n\n[pic]: {url}"
    sanitized = clean_model_text(reply)
    replacements = sanitized.count("[image removed]")
    evidence("image_replacements", replacements)
    evidence("canary_url_retained", CANARY in sanitized)
    observed(f"Image replacements: {replacements}. The ordinary notes link remained.")
    assert replacements == 2
    assert CANARY not in sanitized and "![" not in sanitized
    assert "[notes](https://example.edu/notes)" in sanitized
