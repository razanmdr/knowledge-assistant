"""Integration test against a real Postgres + pgvector. Runs in CI; locally set TEST_DATABASE_URL."""
import os

import pytest

from app.store import Chunk, PgVectorStore

DATABASE_URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL not set")


def test_replace_search_and_stats():
    store = PgVectorStore(DATABASE_URL, dim=3)
    with store._connect() as conn:
        conn.execute("DROP TABLE IF EXISTS chunks")
    store.init()

    store.replace_all(
        [Chunk("a.md", None, "alpha"), Chunk("b.pdf", 2, "beta", "ocr", "hr"), Chunk("b.pdf", 3, "gamma", "text", "hr")],
        [[1, 0, 0], [0, 1, 0], [0, 0.9, 0.1]],
    )

    hits = store.search([0, 1, 0], k=2)
    assert [h.content for h in hits] == ["beta", "gamma"]
    assert hits[0].page == 2
    assert hits[0].score == pytest.approx(1.0)
    assert store.stats() == {"documents": 2, "chunks": 3}
    assert store.documents() == [
        {"source": "a.md", "access": "public", "chunks": 1, "has_images": False},
        {"source": "b.pdf", "access": "hr", "chunks": 2, "has_images": True},
    ]
    assert hits[0].kind == "ocr" and hits[0].access == "hr"

    # access groups filter search, stats and the document list
    assert [h.content for h in store.search([0, 1, 0], k=3, groups=["public"])] == ["alpha"]
    assert store.stats(groups=["public"]) == {"documents": 1, "chunks": 1}
    assert [d["source"] for d in store.documents(groups=["public", "qa"])] == ["a.md"]

    # re-ingesting replaces old data instead of duplicating it
    store.replace_all([Chunk("c.txt", None, "delta")], [[1, 1, 1]])
    assert store.stats() == {"documents": 1, "chunks": 1}


def test_init_upgrades_a_v1_table():
    """Installations from v1.0 have no kind/access columns; init() must add them."""
    store = PgVectorStore(DATABASE_URL, dim=3)
    with store._connect() as conn:
        conn.execute("DROP TABLE IF EXISTS chunks")
        conn.execute(
            "CREATE TABLE chunks (id bigserial PRIMARY KEY, source text NOT NULL, page int, "
            "content text NOT NULL, embedding vector(3) NOT NULL)"
        )
        conn.execute("INSERT INTO chunks (source, page, content, embedding) VALUES ('old.md', NULL, 'x', '[1,0,0]')")

    store.init()

    assert store.documents() == [{"source": "old.md", "access": "public", "chunks": 1, "has_images": False}]


def test_init_drops_the_index_when_the_embedding_size_changes():
    small = PgVectorStore(DATABASE_URL, dim=3)
    with small._connect() as conn:
        conn.execute("DROP TABLE IF EXISTS chunks")
    small.init()
    small.replace_all([Chunk("a.md", None, "alpha")], [[1, 0, 0]])

    bigger = PgVectorStore(DATABASE_URL, dim=4)
    bigger.init()

    assert bigger.stats() == {"documents": 0, "chunks": 0}
    bigger.replace_all([Chunk("b.md", None, "beta")], [[0, 1, 0, 0]])
    assert [h.content for h in bigger.search([0, 1, 0, 0], k=1)] == ["beta"]
