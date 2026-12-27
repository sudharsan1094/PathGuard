from __future__ import annotations

from dataclasses import dataclass

import pytest

from core.config import Settings
from rag.keyword_retriever import BM25KeywordRetriever, KeywordHit
from rag.models import CodeChunk
from rag.retriever import HybridRetriever, reciprocal_rank_fusion
from rag.vector_store import VectorHit


def chunk(chunk_id: str, path: str, symbol: str, content: str, repo: str = "repo-a"):
    return CodeChunk(
        chunk_id=chunk_id,
        repository_id=repo,
        file_path=path,
        language="python",
        symbol_name=symbol,
        start_line=10,
        end_line=14,
        content=content,
        content_hash=f"c-{chunk_id}",
        file_hash=f"f-{path}",
        parser_status="tree_sitter",
    )


@dataclass
class FakeVectorStore:
    hits: list[VectorHit]

    def __post_init__(self):
        self.queries = []

    def count(self):
        return len(self.hits)

    def query(self, embedding, limit):
        self.queries.append((embedding, limit))
        return self.hits[:limit]


class FakeEmbeddings:
    def __init__(self):
        self.queries = []

    @property
    def dimension(self):
        return 3

    def embed_documents(self, texts):
        return [[1.0, 0.0, 0.0] for _ in texts]

    def embed_queries(self, queries):
        self.queries.extend(queries)
        return [[1.0, 0.0, 0.0] for _ in queries]


def test_rrf_combines_rankings_deduplicates_and_preserves_source_fields():
    a = chunk("a", "src/auth.py", "parse_auth", "parse auth")
    b = chunk("b", "src/session.py", "refresh_session", "refresh session")
    c = chunk("c", "src/cache.py", "clear_cache", "clear cache")
    d = chunk("d", "src/retry.py", "retry", "retry")
    semantic = [VectorHit(a, 0.9), VectorHit(b, 0.8), VectorHit(c, 0.7), VectorHit(a, 0.6)]
    keyword = [KeywordHit(b, 8.0), KeywordHit(d, 5.0), KeywordHit(a, 4.0)]

    results = reciprocal_rank_fusion(semantic, keyword, rrf_constant=60)

    assert [result.chunk_id for result in results] == ["b", "a", "d", "c"]
    assert results[0].reciprocal_rank_score == pytest.approx(1 / 61 + 1 / 62)
    assert results[0].semantic_rank == 2 and results[0].keyword_rank == 1
    assert results[0].semantic_score == 0.8 and results[0].keyword_score == 8.0
    assert (results[0].file_path, results[0].symbol_name,
            results[0].start_line, results[0].end_line) == (
                "src/session.py", "refresh_session", 10, 14,
            )
    assert results[0].content == "refresh session"


def test_hybrid_retriever_semantic_keyword_and_rrf_results():
    semantic = chunk("semantic", "src/semantic.py", "locate_user", "user lookup")
    keyword = chunk("keyword", "src/exact.py", "parse_session_header", "header parsing")
    shared = chunk("shared", "src/shared.py", "resolve_session_header", "session header")
    vector_store = FakeVectorStore([VectorHit(semantic, 0.92), VectorHit(shared, 0.83)])
    bm25 = BM25KeywordRetriever("repo-a")
    bm25.add((keyword, shared))
    embeddings = FakeEmbeddings()
    retriever = HybridRetriever(
        vector_store,
        bm25,
        embeddings,
        settings=Settings(rag_retrieval_candidate_k=5, rag_retrieval_top_k=3),
    )

    results = retriever.search("session header", top_k=3)

    assert results[0].chunk_id == "shared"
    assert {result.chunk_id for result in results} == {"semantic", "keyword", "shared"}
    assert embeddings.queries == ["session header"]
    assert vector_store.queries[0][1] == 5


def test_semantic_search_handles_empty_store_without_loading_model():
    vector_store = FakeVectorStore([])
    embeddings = FakeEmbeddings()
    retriever = HybridRetriever(
        vector_store, BM25KeywordRetriever("repo-a"), embeddings,
        settings=Settings(),
    )

    assert retriever.search("find a missing function") == []
    assert embeddings.queries == []


@pytest.mark.parametrize("query", ["", "   ", "!!!", "bad\x00query", "x" * 2049])
def test_hybrid_retriever_rejects_invalid_queries(query):
    retriever = HybridRetriever(
        FakeVectorStore([]), BM25KeywordRetriever("repo-a"), FakeEmbeddings(),
        settings=Settings(),
    )

    with pytest.raises(ValueError):
        retriever.search(query)
