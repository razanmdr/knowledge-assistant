"""Vector stores: pgvector for real use, in-memory for tests.

`groups` arguments restrict results to documents in those access groups; None means no restriction.
"""
import logging
import math
from dataclasses import dataclass

import numpy as np
import psycopg
from pgvector.psycopg import register_vector

from .users import PUBLIC

log = logging.getLogger(__name__)


@dataclass
class Chunk:
    source: str
    page: int | None
    content: str
    kind: str = "text"
    access: str = PUBLIC


@dataclass
class Hit(Chunk):
    score: float = 0.0  # cosine similarity, 1.0 = identical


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
            existing = conn.execute(
                """
                SELECT atttypmod FROM pg_attribute
                WHERE attrelid = to_regclass('chunks') AND attname = 'embedding'
                """
            ).fetchone()
            if existing and existing[0] != self.dim:
                # a different embedding model was configured: old vectors are useless, re-index needed
                log.warning("Embedding size changed (%s -> %s); dropping the old index", existing[0], self.dim)
                conn.execute("DROP TABLE chunks")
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
            # columns added in v1.1; ALTER keeps existing installations working
            conn.execute("ALTER TABLE chunks ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'text'")
            conn.execute(f"ALTER TABLE chunks ADD COLUMN IF NOT EXISTS access text NOT NULL DEFAULT '{PUBLIC}'")

    def replace_all(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        rows = [
            (c.source, c.page, c.content, c.kind, c.access, np.array(e, dtype=np.float32))
            for c, e in zip(chunks, embeddings, strict=True)
        ]
        with self._connect() as conn, conn.transaction():
            conn.execute("TRUNCATE chunks")
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO chunks (source, page, content, kind, access, embedding) VALUES (%s, %s, %s, %s, %s, %s)",
                    rows,
                )

    @staticmethod
    def _where(groups: list[str] | None) -> tuple[str, tuple]:
        return ("WHERE access = ANY(%s)", (groups,)) if groups is not None else ("", ())

    def search(self, embedding: list[float], k: int, groups: list[str] | None = None) -> list[Hit]:
        vector = np.array(embedding, dtype=np.float32)
        where, params = self._where(groups)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT source, page, content, kind, access, 1 - (embedding <=> %s) AS score
                FROM chunks {where} ORDER BY embedding <=> %s LIMIT %s
                """,
                (vector, *params, vector, k),
            ).fetchall()
        return [Hit(r[0], r[1], r[2], r[3], r[4], float(r[5])) for r in rows]

    def stats(self, groups: list[str] | None = None) -> dict:
        where, params = self._where(groups)
        with self._connect() as conn:
            documents, chunks = conn.execute(
                f"SELECT count(DISTINCT source), count(*) FROM chunks {where}", params
            ).fetchone()
        return {"documents": documents, "chunks": chunks}

    def documents(self, groups: list[str] | None = None) -> list[dict]:
        where, params = self._where(groups)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT source, min(access), count(*), bool_or(kind <> 'text')
                FROM chunks {where} GROUP BY source ORDER BY source
                """,
                params,
            ).fetchall()
        return [{"source": s, "access": a, "chunks": n, "has_images": bool(i)} for s, a, n, i in rows]


class InMemoryStore:
    def __init__(self):
        self.items: list[tuple[Chunk, list[float]]] = []

    def init(self) -> None:
        pass

    def replace_all(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        self.items = list(zip(chunks, embeddings, strict=True))

    def _visible(self, groups: list[str] | None):
        return [(c, e) for c, e in self.items if groups is None or c.access in groups]

    def search(self, embedding: list[float], k: int, groups: list[str] | None = None) -> list[Hit]:
        scored = [
            Hit(c.source, c.page, c.content, c.kind, c.access, _cosine(embedding, e))
            for c, e in self._visible(groups)
        ]
        return sorted(scored, key=lambda h: h.score, reverse=True)[:k]

    def stats(self, groups: list[str] | None = None) -> dict:
        visible = self._visible(groups)
        return {"documents": len({c.source for c, _ in visible}), "chunks": len(visible)}

    def documents(self, groups: list[str] | None = None) -> list[dict]:
        docs: dict[str, dict] = {}
        for c, _ in self._visible(groups):
            d = docs.setdefault(c.source, {"source": c.source, "access": c.access, "chunks": 0, "has_images": False})
            d["chunks"] += 1
            d["has_images"] = d["has_images"] or c.kind != "text"
        return [docs[s] for s in sorted(docs)]


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0
