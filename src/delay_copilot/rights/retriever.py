"""Hybrid retrieval over the clause corpus (design decision 5).

dense:        pgvector cosine similarity on BAAI/bge-small-en-v1.5 embeddings
sparse:       Postgres full-text search ranked with ts_rank_cd. Note: this is Postgres' own
              ranking, not true BM25 (Postgres has no BM25 built in); the README says so.
hybrid:       dense + sparse fused with Reciprocal Rank Fusion
hybrid_rerank: the fused top candidates re-scored by a BAAI/bge-reranker-base cross-encoder
"""

import asyncio
import re
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from delay_copilot.rights.chunker import Chunk, corpus

Mode = Literal["dense", "sparse", "hybrid", "hybrid_rerank"]
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
RRF_K = 60
CANDIDATES = 30
RERANK_POOL = 20


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float


def index_text(chunk: Chunk) -> str:
    return f"{chunk.document} {chunk.clause} {chunk.section}: {chunk.text}"


class Embedder:
    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        return self._model

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        vectors = self._load().encode(texts, normalize_embeddings=True, batch_size=32)
        return [[float(x) for x in v] for v in vectors]

    def embed_query(self, query: str) -> list[float]:
        vector = self._load().encode([QUERY_PREFIX + query], normalize_embeddings=True)[0]
        return [float(x) for x in vector]


class Reranker:
    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self._model: Any = None

    def score(self, query: str, passages: list[str]) -> list[float]:
        if self._model is None:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self.model_name)
        return [float(s) for s in self._model.predict([(query, p) for p in passages])]


def or_query(query: str) -> str:
    words = dict.fromkeys(
        w.lower() for w in re.findall(r"[A-Za-z0-9]+", query) if len(w) > 1 or w.isdigit()
    )
    return " | ".join(words)


def rrf(rankings: list[list[str]], k: int = RRF_K) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    for ranking in rankings:
        for position, key in enumerate(ranking, start=1):
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + position)
    return sorted(scores.items(), key=lambda item: item[1], reverse=True)


class Retriever:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        embedder: Embedder,
        reranker: Reranker | None = None,
    ) -> None:
        self.sessions, self.embedder, self.reranker = sessions, embedder, reranker

    async def count(self) -> int:
        async with self.sessions() as session:
            return int(await session.scalar(text("SELECT count(*) FROM rights_chunks")) or 0)

    async def _dense(self, query: str, k: int, jurisdiction: str | None) -> list[str]:
        vector = await asyncio.to_thread(self.embedder.embed_query, query)
        literal = "[" + ",".join(f"{x:.6f}" for x in vector) + "]"
        where = "WHERE jurisdiction = :j" if jurisdiction else ""
        sql = (
            f"SELECT key FROM rights_chunks {where} "
            "ORDER BY embedding <=> CAST(:v AS vector) LIMIT :k"
        )
        params: dict[str, Any] = {"v": literal, "k": k}
        if jurisdiction:
            params["j"] = jurisdiction
        async with self.sessions() as session:
            return [row[0] for row in await session.execute(text(sql), params)]

    async def _sparse(self, query: str, k: int, jurisdiction: str | None) -> list[str]:
        tsquery = or_query(query)
        if not tsquery:
            return []
        extra = "AND jurisdiction = :j" if jurisdiction else ""
        sql = (
            "WITH q AS (SELECT to_tsquery('english', :tq) AS query) "
            "SELECT key FROM rights_chunks, q "
            f"WHERE tsv @@ q.query {extra} ORDER BY ts_rank_cd(tsv, q.query) DESC LIMIT :k"
        )
        params: dict[str, Any] = {"tq": tsquery, "k": k}
        if jurisdiction:
            params["j"] = jurisdiction
        async with self.sessions() as session:
            return [row[0] for row in await session.execute(text(sql), params)]

    async def search(
        self, query: str, mode: Mode = "hybrid_rerank", k: int = 5, jurisdiction: str | None = None
    ) -> list[Hit]:
        index = corpus()
        if mode == "dense":
            keys = await self._dense(query, k, jurisdiction)
            return [Hit(index[key], 1.0 / (rank + 1)) for rank, key in enumerate(keys)]
        if mode == "sparse":
            keys = await self._sparse(query, k, jurisdiction)
            return [Hit(index[key], 1.0 / (rank + 1)) for rank, key in enumerate(keys)]
        dense, sparse = await asyncio.gather(
            self._dense(query, CANDIDATES, jurisdiction),
            self._sparse(query, CANDIDATES, jurisdiction),
        )
        fused = rrf([dense, sparse])
        if mode == "hybrid" or self.reranker is None:
            return [Hit(index[key], score) for key, score in fused[:k]]
        pool = [index[key] for key, _ in fused[:RERANK_POOL]]
        scores = await asyncio.to_thread(self.reranker.score, query, [index_text(c) for c in pool])
        ranked = sorted(zip(pool, scores, strict=True), key=lambda pair: pair[1], reverse=True)
        return [Hit(chunk, score) for chunk, score in ranked[:k]]
