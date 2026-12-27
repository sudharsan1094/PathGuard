"""Keyword, semantic and reciprocal-rank-fused retrieval for one repository."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence

from core.config import Settings, get_settings
from rag.embeddings import EmbeddingProvider
from rag.keyword_retriever import BM25KeywordRetriever, KeywordHit, tokenize
from rag.vector_store import ChromaVectorStore, VectorHit


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    """A source-located result with independent source scores and the fused RRF score."""

    chunk_id: str
    repository_id: str
    file_path: str
    language: str
    symbol_name: str | None
    start_line: int
    end_line: int
    content: str
    semantic_score: float | None
    keyword_score: float | None
    reciprocal_rank_score: float
    semantic_rank: int | None
    keyword_rank: int | None


class Reranker(Protocol):
    """Optional reranking extension. Phase 2 ships no model-backed implementation."""

    def rerank(self, query: str, candidates: Sequence[RetrievalResult]
               ) -> Sequence[RetrievalResult]: ...


class HybridRetriever:
    """Retrieve bounded semantic and BM25 lists, then fuse their ranks with RRF."""

    def __init__(
        self,
        vector_store: ChromaVectorStore,
        keyword_retriever: BM25KeywordRetriever,
        embedding_provider: EmbeddingProvider,
        *,
        settings: Settings | None = None,
        reranker: Reranker | None = None,
    ):
        self.settings = settings or get_settings()
        self.vector_store = vector_store
        self.keyword_retriever = keyword_retriever
        self.embedding_provider = embedding_provider
        self.reranker = reranker
        if self.settings.rag_retrieval_top_k < 1:
            raise ValueError("Default retrieval top_k must be positive.")
        if self.settings.rag_retrieval_candidate_k < 1:
            raise ValueError("Default candidate_k must be positive.")
        if self.settings.rag_rrf_constant < 1:
            raise ValueError("RRF constant must be positive.")

    def semantic_search(self, query: str, limit: int | None = None) -> list[VectorHit]:
        normalized = _validate_query(query, self.settings.rag_max_query_chars)
        result_limit = self.settings.rag_retrieval_candidate_k if limit is None else limit
        if result_limit < 1:
            raise ValueError("Semantic retrieval limit must be positive.")
        if self.vector_store.count() == 0:
            return []
        embedding = self.embedding_provider.embed_queries([normalized])[0]
        return self.vector_store.query(embedding, result_limit)

    def keyword_search(self, query: str, limit: int | None = None) -> list[KeywordHit]:
        normalized = _validate_query(query, self.settings.rag_max_query_chars)
        result_limit = self.settings.rag_retrieval_candidate_k if limit is None else limit
        return self.keyword_retriever.search(normalized, result_limit)

    def search(self, query: str, *, top_k: int | None = None,
               candidate_k: int | None = None) -> list[RetrievalResult]:
        normalized = _validate_query(query, self.settings.rag_max_query_chars)
        final_limit = self.settings.rag_retrieval_top_k if top_k is None else top_k
        candidate_limit = (self.settings.rag_retrieval_candidate_k
                           if candidate_k is None else candidate_k)
        if final_limit < 1 or candidate_limit < 1:
            raise ValueError("Retrieval limits must be positive.")
        candidate_limit = max(final_limit, candidate_limit)
        semantic_hits = self.semantic_search(normalized, candidate_limit)
        keyword_hits = self.keyword_search(normalized, candidate_limit)
        fused = reciprocal_rank_fusion(
            semantic_hits,
            keyword_hits,
            rrf_constant=self.settings.rag_rrf_constant,
        )
        if self.reranker is not None and fused:
            fused = list(self.reranker.rerank(normalized, fused))
        return fused[:final_limit]


def reciprocal_rank_fusion(
    semantic_hits: Sequence[VectorHit],
    keyword_hits: Sequence[KeywordHit],
    *,
    rrf_constant: int = 60,
) -> list[RetrievalResult]:
    """Fuse result rankings using sum(1 / (rrf_constant + one-based rank))."""

    if rrf_constant < 1:
        raise ValueError("RRF constant must be positive.")
    merged: dict[str, dict[str, object]] = {}
    for source, hits in (("semantic", semantic_hits), ("keyword", keyword_hits)):
        seen: set[str] = set()
        for rank, hit in enumerate(hits, start=1):
            chunk = hit.chunk
            if chunk.chunk_id in seen:
                continue
            seen.add(chunk.chunk_id)
            entry = merged.setdefault(chunk.chunk_id, {
                "chunk": chunk,
                "semantic_score": None,
                "keyword_score": None,
                "semantic_rank": None,
                "keyword_rank": None,
                "rrf": 0.0,
            })
            entry[f"{source}_score"] = float(hit.score)
            entry[f"{source}_rank"] = rank
            entry["rrf"] = float(entry["rrf"]) + 1.0 / (rrf_constant + rank)

    results = []
    for entry in merged.values():
        chunk = entry["chunk"]
        results.append(RetrievalResult(
            chunk_id=chunk.chunk_id,
            repository_id=chunk.repository_id,
            file_path=chunk.file_path,
            language=chunk.language,
            symbol_name=chunk.symbol_name,
            start_line=chunk.start_line,
            end_line=chunk.end_line,
            content=chunk.content,
            semantic_score=entry["semantic_score"],
            keyword_score=entry["keyword_score"],
            reciprocal_rank_score=float(entry["rrf"]),
            semantic_rank=entry["semantic_rank"],
            keyword_rank=entry["keyword_rank"],
        ))
    return sorted(results, key=lambda result: (
        -result.reciprocal_rank_score,
        result.file_path,
        result.start_line,
        result.chunk_id,
    ))


def _validate_query(query: str, max_chars: int) -> str:
    if not isinstance(query, str):
        raise TypeError("Retrieval query must be a string.")
    normalized = query.strip()
    if not normalized or "\x00" in normalized:
        raise ValueError("Retrieval query must contain searchable text.")
    if len(normalized) > max_chars:
        raise ValueError("Retrieval query exceeds the configured length limit.")
    if not tokenize(normalized):
        raise ValueError("Retrieval query does not contain searchable tokens.")
    return normalized
