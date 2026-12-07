"""C8 citation checks in a whole grading run, against the real database (C06, C26, C30)."""

import pytest

from backend.agents.grading import citations
from backend.llm import fake
from tests.support.grading import gradable_assignment

GOOD, OTHER = "https://public.example.edu/good", "https://public.example.edu/other"


@pytest.fixture
def run(rubrica_db, monkeypatch):
    """Grade one submission with this text; returns (grade detail, grading)."""
    worlds = []

    def start(text: str, fetch=None):
        world = gradable_assignment(rubrica_db, monkeypatch, {"alice": text})
        grading = world.__enter__()
        worlds.append(world)
        monkeypatch.setattr(fake, "_installed", fake.FakeLLM("citations"))
        grading.pages.update({GOOD: "Synthetic evidence", OTHER: "Something else"})
        if fetch:
            monkeypatch.setattr(citations, "fetch", fetch)
        grading.start()
        grade = grading.review()["alice"]
        return grading.client.get(f"/proposed-grades/{grade['id']}").json, grading

    yield start
    for world in worlds:
        world.__exit__(None, None, None)


def _verdicts(detail: dict) -> list[str]:
    return sorted(c["verdict"] for c in detail["citations"])


def test_c8_supported_citation_sets_no_flag(run):
    detail, grading = run(f"A claim ({GOOD}). Another claim, {GOOD}.")
    assert _verdicts(detail) == ["supports", "supports"] and detail["flags"] == []
    assert grading.fetched == [GOOD]  # two claims, one visit


def test_c8_unrelated_and_blocked_pages_flag_the_grade(run):
    detail, _ = run(f"A claim {GOOD}. Second {OTHER}. Third https://blocked.example.edu/x.")
    assert _verdicts(detail) == ["supports", "unreadable", "unrelated"]
    assert detail["flags"] == ["citation_not_supported"] and detail["total"] == 3
    assert len(fake.installed().recorder.for_role("checker")) == 2  # nothing to read in the third


def test_c8_only_five_are_checked_and_a_sixth_flags_the_grade(run):
    detail, _ = run(" ".join(f"Claim number {n} cites {GOOD}." for n in range(6)))
    assert _verdicts(detail) == ["supports"] * 5
    assert detail["flags"] == ["citation_not_supported"]


def test_c8_fetcher_outage_still_grades_and_flags(run):
    def down(*_args):
        raise OSError("down")

    detail, _ = run(f"A claim {GOOD}.", fetch=down)
    assert detail["citations"] == [] and detail["flags"] == ["citation_not_supported"]
    assert detail["total"] == 3
