from __future__ import annotations

from pathlib import Path

import pytest

from core.config import Settings
from rag.indexer import IndexUpdateError, RepositoryRAGIndexer
from rag.embeddings import ModelLoadError


class FakeEmbeddings:
    model_name = "fake-test-model"
    revision = "test-rev"

    def __init__(self, fail=False):
        self.calls: list[list[str]] = []
        self.fail = fail

    @property
    def dimension(self):
        return 3

    def embed_documents(self, texts):
        self.calls.append(list(texts))
        if self.fail:
            self.fail = False
            raise RuntimeError("mock model failure")
        return [[1.0, 0.0, 0.0] for _ in texts]

    def embed_queries(self, queries):
        return [[1.0, 0.0, 0.0] for _ in queries]


@pytest.fixture
def repo_env(tmp_path: Path):
    allowed = tmp_path / "repos"
    repo = allowed / "sample"
    repo.mkdir(parents=True)
    settings = Settings(target_repos=allowed, rag_index_dir=tmp_path / "rag-db")
    return settings, repo


def test_only_new_and_modified_chunks_are_embedded_and_deleted_chunks_are_removed(repo_env):
    settings, repo = repo_env
    first = repo / "auth.py"
    second = repo / "cache.py"
    first.write_text("def parse_bearer_token(value): return value\n", encoding="utf-8")
    second.write_text("def clear_profile_cache(user): return True\n", encoding="utf-8")
    embeddings = FakeEmbeddings()
    indexer = RepositoryRAGIndexer(repo, settings=settings, embedding_provider=embeddings)

    initial = indexer.index_repository()
    assert len(initial.upsert_chunks) == 2
    assert len(embeddings.calls[0]) == 2
    assert indexer.vector_store.count() == 2

    unchanged = indexer.index_repository()
    assert unchanged.unchanged_files == ("auth.py", "cache.py")
    assert len(embeddings.calls) == 1

    first.write_text("def parse_access_token(value): return value\n", encoding="utf-8")
    updated = indexer.index_repository()
    old_chunk_ids = set(updated.delete_chunk_ids)
    assert updated.modified_files == ("auth.py",)
    assert len(updated.upsert_chunks) == 1
    assert len(updated.delete_chunk_ids) == 1
    assert len(embeddings.calls[-1]) == 1
    assert indexer.vector_store.count() == 2
    assert old_chunk_ids.isdisjoint(chunk.chunk_id
                                    for chunk in indexer.vector_store.get_all_chunks())
    assert indexer.keyword_retriever.search("bearer") == []
    assert indexer.search("parse_access_token")[0].symbol_name == "parse_access_token"

    second.unlink()
    deleted = indexer.index_repository()
    assert deleted.deleted_files == ("cache.py",)
    assert len(deleted.delete_chunk_ids) == 1
    assert deleted.upsert_chunks == ()
    assert indexer.vector_store.count() == 1
    assert indexer.keyword_retriever.search("clear_profile_cache") == []


def test_restart_restores_file_hashes_and_keyword_documents_without_reembedding(repo_env):
    settings, repo = repo_env
    (repo / "service.py").write_text("def refresh_session_cookie(): return True\n")
    first_embeddings = FakeEmbeddings()
    first = RepositoryRAGIndexer(repo, settings=settings, embedding_provider=first_embeddings)
    initial = first.index_repository()
    assert initial.added_files == ("service.py",)

    reopened_embeddings = FakeEmbeddings()
    reopened = RepositoryRAGIndexer(repo, settings=settings, embedding_provider=reopened_embeddings)
    assert reopened.keyword_retriever.search("refresh_session_cookie")
    update = reopened.index_repository()

    assert update.unchanged_files == ("service.py",)
    assert update.upsert_chunks == ()
    assert reopened_embeddings.calls == []


def test_identical_chunk_content_reuses_persisted_embedding(repo_env):
    settings, repo = repo_env
    source = "def shared_helper(value: str) -> str: return value.strip()\n"
    (repo / "first.py").write_text(source, encoding="utf-8")
    embeddings = FakeEmbeddings()
    indexer = RepositoryRAGIndexer(repo, settings=settings, embedding_provider=embeddings)
    indexer.index_repository()
    assert len(embeddings.calls) == 1

    (repo / "second.py").write_text(source, encoding="utf-8")
    update = indexer.index_repository()
    assert update.added_files == ("second.py",)
    assert len(embeddings.calls) == 1
    assert indexer.vector_store.count() == 2


def test_empty_and_unsupported_repositories_do_not_load_model(repo_env):
    settings, repo = repo_env
    (repo / "readme.txt").write_text("unsupported")
    embeddings = FakeEmbeddings()
    indexer = RepositoryRAGIndexer(repo, settings=settings, embedding_provider=embeddings)

    update = indexer.index_repository()

    assert update.chunks == ()
    assert embeddings.calls == []
    assert indexer.search("missing function") == []


def test_failed_model_inference_restores_incremental_snapshot_for_retry(repo_env):
    settings, repo = repo_env
    path = repo / "service.py"
    path.write_text("def load_profile(): return None\n")
    embeddings = FakeEmbeddings(fail=True)
    indexer = RepositoryRAGIndexer(repo, settings=settings, embedding_provider=embeddings)

    with pytest.raises(IndexUpdateError, match="retry indexing"):
        indexer.index_repository()
    assert indexer.index_manager.get_chunks(repo) == ()
    assert indexer.vector_store.count() == 0

    update = indexer.index_repository()
    assert update.added_files == ("service.py",)
    assert indexer.vector_store.count() == 1


def test_explicit_bm25_only_fallback_indexes_and_reports_degraded_mode(repo_env):
    settings, repo = repo_env
    settings = Settings(target_repos=settings.target_repos, rag_index_dir=settings.rag_index_dir,
                        rag_allow_keyword_only=True)
    (repo / "service.py").write_text("def refresh_session_cookie(): return True\n")

    class MissingModel(FakeEmbeddings):
        def embed_documents(self, texts):
            raise ModelLoadError("model not cached")

    indexer = RepositoryRAGIndexer(repo, settings=settings, embedding_provider=MissingModel())
    update = indexer.index_repository()

    assert update.added_files == ("service.py",)
    assert indexer.keyword_only
    assert indexer.vector_store.count() == 0
    result = indexer.search("refresh_session_cookie")
    assert result and result[0].symbol_name == "refresh_session_cookie"
    assert result[0].semantic_score is None
    assert result[0].keyword_score is not None
