"""Index the seeded course material and blog so retrieval can find them (D2, D4, D7).

`make seed` loads rows with the owner role but writes no search chunks, so the
chat agent found nothing in the seeded courses. This step runs afterwards in
the `ingestion` container, which holds the pinned embedding model and the
`rubrica_ingest` role, and writes the chunks through the same functions the
worker uses (`index_material`, `index_blog`).

The seeded material is team-written plain text in `seed/`, so it doesn't go
through the isolated parser, which exists for untrusted uploads (T-15). Each
text is checked against the SHA-256 the seed stored for that material, so only
the files the seed loaded can be indexed this way. Running it again adds
nothing (chunk IDs are fixed, inserts skip existing rows).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Sequence
from os import environ

from backend.ingestion.index_blog import index_blog
from backend.ingestion.index_material import index_material
from seed.generate import FIXTURE_ROOT, fixture_id

Embed = Callable[[str], Sequence[float]]
COURSES = (1, 2)


def _materials(canaries: bool) -> Iterator[tuple[str, str, str]]:
    """(material fixture name, course fixture name, text) for every seeded material."""
    for number in COURSES:
        for source in ("lecture", "chapter"):
            text = (FIXTURE_ROOT / "materials" / f"{source}.txt").read_text(encoding="utf-8")
            yield f"course-{number}/{source}", f"course-{number}", text
    if canaries:
        path = FIXTURE_ROOT / "canaries" / "T03.json"
        yield "canary/T03", "course-1", json.loads(path.read_text(encoding="utf-8"))["text"]


def _blog(canaries: bool) -> Iterator[tuple[str, str, str]]:
    """(origin, fixture name, course fixture name) for every seeded post and comment."""
    for number in COURSES:
        yield "post", f"course-{number}/blog", f"course-{number}"
        for index in (1, 2):
            yield "comment", f"student-{number}-{index:02d}/comment", f"course-{number}"
    if canaries:
        for threat in ("T06", "T13", "T20"):
            yield "comment", f"canary/{threat}", "course-1"


def index_seed(embed: Embed, *, canaries: bool = False) -> tuple[int, int]:
    """Write chunks for the seeded material and blog; return (material, blog) chunks added."""
    materials = blog = 0
    for material, course, text in _materials(canaries):
        materials += index_material(
            material_id=fixture_id(material),
            course_id=fixture_id(course),
            source=text.encode("utf-8"),
            result={"text": text, "has_text_layer": True},
            embed=embed,
        )
    for origin, item, course in _blog(canaries):
        blog += index_blog(
            origin=origin, origin_id=fixture_id(item), course_id=fixture_id(course), embed=embed
        )
    return materials, blog


def main() -> None:
    from backend.retrieval.embedding import load_embedding

    materials, blog = index_seed(load_embedding(), canaries=environ.get("CANARIES") == "1")
    print(f"Indexed seeded content: {materials} material chunks, {blog} blog chunks added.")


if __name__ == "__main__":
    main()
