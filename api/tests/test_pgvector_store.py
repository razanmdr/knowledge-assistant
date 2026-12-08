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
        [Chunk("a.md", None, "alpha"), Chunk("b.pdf", 2, "beta"), Chunk("b.pdf", 3, "gamma")],
        [[1, 0, 0], [0, 1, 0], [0, 0.9, 0.1]],
    )

    hits = store.search([0, 1, 0], k=2)
    assert [h.content for h in hits] == ["beta", "gamma"]
    assert hits[0].page == 2
    assert hits[0].score == pytest.approx(1.0)
    assert store.stats() == {"documents": 2, "chunks": 3}
    assert store.documents() == [{"source": "a.md", "chunks": 1}, {"source": "b.pdf", "chunks": 2}]

    # re-ingesting replaces old data instead of duplicating it
    store.replace_all([Chunk("c.txt", None, "delta")], [[1, 1, 1]])
    assert store.stats() == {"documents": 1, "chunks": 1}
