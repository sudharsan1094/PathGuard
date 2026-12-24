from __future__ import annotations

from dataclasses import replace

import pytest

from rag.models import CodeChunk
from rag.vector_store import ChromaVectorStore, VectorStoreError, _chunk_from_record


def chunk(chunk_id="chunk-a", repo="repo-a", path="src/example.py", symbol="parse_value",
          content="def parse_value(): return 1"):
    return CodeChunk(
        chunk_id=chunk_id,
        repository_id=repo,
        file_path=path,
        language="python",
        symbol_name=symbol,
        start_line=2,
        end_line=4,
        content=content,
        content_hash=f"hash-{content}",
        file_hash=f"file-{path}",
        parser_status="tree_sitter",
    )


def test_chroma_persistence_upsert_query_and_delete(tmp_path):
    store_path = tmp_path / "chroma"
    original = chunk()
    store = ChromaVectorStore(store_path, "repo-a", embedding_model="fake", embedding_revision="r1")
    store.upsert((original,), ([1.0, 0.0, 0.0],))
    assert store.count() == 1
    del store

    reopened = ChromaVectorStore(
        store_path, "repo-a", embedding_model="fake", embedding_revision="r1",
    )
    restored = reopened.get_all_chunks()
    hits = reopened.query([1.0, 0.0, 0.0], 5)
    assert len(restored) == 1
    assert restored[0] == original
    assert hits[0].chunk == original
    assert hits[0].score == pytest.approx(1.0)

    updated = replace(original, content="def parse_value(): return 2",
                      content_hash="new-content-hash", file_hash="new-file-hash")
    reopened.upsert((updated,), ([0.0, 1.0, 0.0],))
    assert reopened.count() == 1
    assert reopened.get_all_chunks()[0].content == updated.content
    assert reopened.query([0.0, 1.0, 0.0], 1)[0].score == pytest.approx(1.0)

    reopened.delete((updated.chunk_id,))
    assert reopened.count() == 0
    assert reopened.query([1.0, 0.0, 0.0], 1) == []


def test_collections_isolate_repositories_in_one_persistent_directory(tmp_path):
    store_path = tmp_path / "chroma"
    first = ChromaVectorStore(store_path, "repo-a")
    second = ChromaVectorStore(store_path, "repo-b")
    first_chunk = chunk(repo="repo-a")
    second_chunk = chunk(repo="repo-b", path="src/other.py", symbol="other")
    first.upsert((first_chunk,), ([1.0, 0.0],))
    second.upsert((second_chunk,), ([1.0, 0.0],))

    assert [item.file_path for item in first.get_all_chunks()] == ["src/example.py"]
    assert [item.file_path for item in second.get_all_chunks()] == ["src/other.py"]
    assert first.collection_name != second.collection_name


def test_vector_store_rejects_cross_repository_and_invalid_vectors(tmp_path):
    store = ChromaVectorStore(tmp_path / "chroma", "repo-a")

    with pytest.raises(ValueError, match="another repository"):
        store.upsert((chunk(repo="repo-b"),), ([1.0, 0.0],))
    with pytest.raises(ValueError, match="finite"):
        store.upsert((chunk(),), ([float("inf"), 0.0],))
    with pytest.raises(ValueError, match="lengths"):
        store.upsert((chunk(),), ())


def test_persistent_collection_rejects_a_different_model_revision(tmp_path):
    path = tmp_path / "chroma"
    ChromaVectorStore(path, "repo-a", embedding_model="model-a", embedding_revision="r1")

    with pytest.raises(VectorStoreError, match="different embedding model"):
        ChromaVectorStore(path, "repo-a", embedding_model="model-a", embedding_revision="r2")


def test_embedding_cache_reuses_vectors_by_content_hash(tmp_path):
    store = ChromaVectorStore(tmp_path / "chroma", "repo-a", embedding_model="fake", embedding_revision="r1")
    original = chunk()
    store.upsert((original,), ([0.25, 0.5, 0.75],))

    assert store.embedding_for_content(original.content_hash) == pytest.approx([0.25, 0.5, 0.75])
    assert store.embedding_for_content("absent") is None


def test_restored_chunk_metadata_rejects_unsafe_paths_and_invalid_line_ranges():
    metadata = chunk().metadata()
    metadata["file_path"] = "../.env"
    with pytest.raises(VectorStoreError, match="incomplete or invalid"):
        _chunk_from_record("chunk-a", "private content", metadata, "repo-a")

    metadata = chunk().metadata()
    metadata["end_line"] = 1
    with pytest.raises(VectorStoreError, match="incomplete or invalid"):
        _chunk_from_record("chunk-a", "private content", metadata, "repo-a")
