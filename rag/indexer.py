"""Persistent incremental coordinator joining Phase 1 hashes with Phase 2 stores."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from core.config import Settings, get_settings
from core.paths import validate_repo
from rag.chunker import CodeChunker
from rag.embeddings import CodeRankEmbedProvider, EmbeddingError, EmbeddingProvider
from rag.index_manager import IndexManager, IndexUpdate
from rag.ingestion import RepositoryIngestor, repository_identity
from rag.keyword_retriever import BM25KeywordRetriever
from rag.models import CodeChunk
from rag.retriever import HybridRetriever, RetrievalResult, reciprocal_rank_fusion
from rag.vector_store import ChromaVectorStore


class IndexUpdateError(RuntimeError):
    """A persistent index update failed and should be retried."""


class RepositoryRAGIndexer:
    """Maintain persistent vectors and an incremental in-memory keyword index per repository."""

    def __init__(
        self,
        repo_path: str | Path,
        *,
        settings: Settings | None = None,
        embedding_provider: EmbeddingProvider | None = None,
        index_manager: IndexManager | None = None,
        vector_store: Any = None,
    ):
        self.settings = settings or get_settings()
        self.ingestor = RepositoryIngestor(self.settings)
        self.repo_path = validate_repo(repo_path, self.settings)
        self.repository_id = repository_identity(self.repo_path)
        self.index_manager = index_manager or IndexManager(
            self.ingestor,
            CodeChunker(self.settings),
        )
        self.embedding_provider = embedding_provider or CodeRankEmbedProvider(self.settings)
        self.keyword_only = False
        self.vector_store = vector_store or ChromaVectorStore(
            self.settings.rag_index_dir,
            self.repository_id,
            embedding_model=getattr(self.embedding_provider, "model_name", None),
            embedding_revision=getattr(self.embedding_provider, "revision", None),
        )
        self.keyword_retriever = BM25KeywordRetriever(
            self.repository_id,
            max_query_chars=self.settings.rag_max_query_chars,
        )
        persisted_chunks = self.vector_store.get_all_chunks()
        self.index_manager.restore_snapshot(self.repo_path, persisted_chunks)
        self.keyword_retriever.replace_all(persisted_chunks)
        self.retriever = HybridRetriever(
            self.vector_store,
            self.keyword_retriever,
            self.embedding_provider,
            settings=self.settings,
        )

    def index_repository(self) -> IndexUpdate:
        """Apply only changed source chunks and remove obsolete persistent records."""

        old_snapshot = self.index_manager.get_chunks(self.repo_path)
        update = self.index_manager.index_repository(self.repo_path)
        try:
            if update.upsert_chunks:
                if not self.keyword_only:
                    try:
                        embeddings: list[list[float] | None] = [
                            self.vector_store.embedding_for_content(chunk.content_hash)
                            if hasattr(self.vector_store, "embedding_for_content") else None
                            for chunk in update.upsert_chunks
                        ]
                        missing = [index for index, vector in enumerate(embeddings)
                                   if vector is None]
                        if missing:
                            generated = self.embedding_provider.embed_documents(
                                [update.upsert_chunks[index].content for index in missing]
                            )
                            for index, vector in zip(missing, generated, strict=True):
                                embeddings[index] = vector
                        if any(vector is None for vector in embeddings):
                            raise EmbeddingError("The embedding cache returned an incomplete batch.")
                        self.vector_store.upsert(update.upsert_chunks, embeddings)
                    except EmbeddingError:
                        if not self.settings.rag_allow_keyword_only:
                            raise
                        self.keyword_only = True
            if update.delete_chunk_ids:
                self.vector_store.delete(update.delete_chunk_ids)
            self.keyword_retriever.remove(update.delete_chunk_ids)
            self.keyword_retriever.add(update.upsert_chunks)
            return update
        except Exception as error:  # noqa: BLE001 - recover a retryable, consistent local state
            self.index_manager.restore_snapshot(self.repo_path, old_snapshot)
            try:
                self.keyword_retriever.replace_all(self.vector_store.get_all_chunks())
            except Exception:  # noqa: BLE001 - next call retries idempotent vector upserts/deletes
                self.keyword_retriever.replace_all(old_snapshot)
            raise IndexUpdateError(
                "The repository index update failed; retry indexing to reconcile persistent state."
            ) from error

    def search(self, query: str, *, top_k: int | None = None) -> list[RetrievalResult]:
        """Search this repository only using semantic, keyword and RRF retrieval."""
        if self.keyword_only:
            limit = self.settings.rag_retrieval_top_k if top_k is None else top_k
            if limit < 1:
                raise ValueError("Retrieval top_k must be positive.")
            hits = self.keyword_retriever.search(query, limit)
            return reciprocal_rank_fusion([], hits, rrf_constant=self.settings.rag_rrf_constant)
        return self.retriever.search(query, top_k=top_k)

    def restore(self, chunks: tuple[CodeChunk, ...]) -> int:
        """Restore helper exposed for alternate stores and controlled test fixtures."""

        count = self.index_manager.restore_snapshot(self.repo_path, chunks)
        self.keyword_retriever.replace_all(chunks)
        return count
