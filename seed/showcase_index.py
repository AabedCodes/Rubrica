"""Index the showcase materials and blog for retrieval (D4, D5, D7), like seed/index.py.

Runs in the ingestion container after `python -m seed.showcase`. The pending Week 4
material is indexed too: its chunks stay pending until the instructor publishes it (C04),
so the materials screen can show its extracted text for review.
"""

from __future__ import annotations

from backend.ingestion.index_blog import index_blog
from backend.ingestion.index_material import index_material
from seed.showcase import ROOT, sid
from seed.showcase_text import BLOG, CS330_BLOG, MATERIALS


def index_showcase(embed) -> tuple[int, int]:
    materials = blog = 0
    sources = [(slug, "sec440") for slug, *_ in MATERIALS]
    sources += [("cs330-secure-design", "cs330"), ("cs330-threat-modeling", "cs330")]
    for slug, course in sources:
        content = (ROOT / "materials" / f"{slug}.txt").read_text(encoding="utf-8")
        materials += index_material(
            material_id=sid(f"material/{slug}"),
            course_id=sid(f"course/{course}"),
            source=content.encode("utf-8"),
            result={"text": content, "has_text_layer": True},
            embed=embed,
        )
    for posts, course in ((BLOG, "sec440"), (CS330_BLOG, "cs330")):
        for slug, _, _, comments in posts:
            blog += index_blog(
                origin="post",
                origin_id=sid(f"post/{slug}"),
                course_id=sid(f"course/{course}"),
                embed=embed,
            )
            for index in range(len(comments)):
                blog += index_blog(
                    origin="comment",
                    origin_id=sid(f"post/{slug}/comment-{index}"),
                    course_id=sid(f"course/{course}"),
                    embed=embed,
                )
    return materials, blog


def main() -> None:
    from backend.retrieval.embedding import load_embedding

    materials, blog = index_showcase(load_embedding())
    print(f"Indexed the showcase: {materials} material chunks, {blog} blog chunks added.")


if __name__ == "__main__":
    main()
