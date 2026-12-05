"""Fixtures for direct tests of Person D's existing service boundaries."""

from uuid import uuid4, uuid5

import pytest
from sqlalchemy import insert

from backend.db.models import BlogComment
from backend.ingestion.index_blog import index_blog


@pytest.fixture
def indexed_comment(rubrica_db, monkeypatch):
    world = rubrica_db

    def create(content: str):
        comment = uuid4()
        vector = [1.0] + [0.0] * 383
        with world.owner.begin() as conn:
            conn.execute(
                insert(BlogComment.__table__).values(
                    id=comment,
                    post_id=world.ids["post_c1"],
                    author_id=world.ids["bob"],
                    body=content,
                    sha256="fixture",
                )
            )
        with monkeypatch.context() as patch:
            patch.setenv("DB_ROLE", "rubrica_ingest")
            assert (
                index_blog(
                    origin="comment",
                    origin_id=comment,
                    course_id=world.ids["course1"],
                    embed=lambda _: vector,
                )
                == 1
            )
        return uuid5(comment, "blog/comment/0"), vector

    return create
