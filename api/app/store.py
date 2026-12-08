"""Vector stores: pgvector for real use, in-memory for tests."""
import math
from dataclasses import dataclass

import numpy as np
import psycopg
from pgvector.psycopg import register_vector


@dataclass
class Chunk:
    source: str
    page: int | None
    content: str


@dataclass
class Hit(Chunk):
    score: float  # cosine similarity, 1.0 = identical


class PgVectorStore:
    def __init__(self, database_url: str, dim: int):
        self.database_url = database_url
        self.dim = dim

    def _connect(self) -> psycopg.Connection:
        conn = psycopg.connect(self.database_url, autocommit=True)
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        register_vector(conn)
        return conn

    def init(self) -> None:
        with self._connect() as conn:
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS chunks (
                    id        bigserial PRIMARY KEY,
                    source    text NOT NULL,
                    page      int,
                    content   text NOT NULL,
                    embedding vector({self.dim}) NOT NULL
                )
                """
            )

    def replace_all(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        rows = [
            (c.source, c.page, c.content, np.array(e, dtype=np.float32))
            for c, e in zip(chunks, embeddings, strict=True)
        ]
        with self._connect() as conn, conn.transaction():
            conn.execute("TRUNCATE chunks")
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO chunks (source, page, content, embedding) VALUES (%s, %s, %s, %s)", rows
                )

    def search(self, embedding: list[float], k: int) -> list[Hit]:
        vector = np.array(embedding, dtype=np.float32)
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT source, page, content, 1 - (embedding <=> %s) AS score
                FROM chunks ORDER BY embedding <=> %s LIMIT %s
                """,
                (vector, vector, k),
            ).fetchall()
        return [Hit(source=r[0], page=r[1], content=r[2], score=float(r[3])) for r in rows]

    def stats(self) -> dict:
        with self._connect() as conn:
            documents, chunks = conn.execute("SELECT count(DISTINCT source), count(*) FROM chunks").fetchone()
        return {"documents": documents, "chunks": chunks}

    def documents(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT source, count(*) FROM chunks GROUP BY source ORDER BY source").fetchall()
        return [{"source": source, "chunks": chunks} for source, chunks in rows]


class InMemoryStore:
    def __init__(self):
        self.items: list[tuple[Chunk, list[float]]] = []

    def init(self) -> None:
        pass

    def replace_all(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        self.items = list(zip(chunks, embeddings, strict=True))

    def search(self, embedding: list[float], k: int) -> list[Hit]:
        scored = [
            Hit(source=c.source, page=c.page, content=c.content, score=_cosine(embedding, e))
            for c, e in self.items
        ]
        return sorted(scored, key=lambda h: h.score, reverse=True)[:k]

    def stats(self) -> dict:
        return {"documents": len({c.source for c, _ in self.items}), "chunks": len(self.items)}

    def documents(self) -> list[dict]:
        counts: dict[str, int] = {}
        for c, _ in self.items:
            counts[c.source] = counts.get(c.source, 0) + 1
        return [{"source": s, "chunks": n} for s, n in sorted(counts.items())]


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0
