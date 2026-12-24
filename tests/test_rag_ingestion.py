from __future__ import annotations

import os
from pathlib import Path

import pytest

from core.config import Settings
from rag.chunker import CodeChunker
from rag.index_manager import IndexManager
from rag.ingestion import IndexingLimitError, RepositoryIngestor


@pytest.fixture
def repo_env(tmp_path: Path):
    allowed = tmp_path / "repos"
    allowed.mkdir()
    repo = allowed / "sample"
    repo.mkdir()
    settings = Settings(target_repos=allowed)
    return settings, repo


def manager_for(settings: Settings) -> IndexManager:
    return IndexManager(RepositoryIngestor(settings), CodeChunker(settings))


def test_incremental_index_detects_new_modified_unchanged_and_deleted_files(repo_env):
    settings, repo = repo_env
    source = repo / "calc.py"
    source.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    manager = manager_for(settings)

    first = manager.index_repository(repo)
    assert first.added_files == ("calc.py",)
    assert first.modified_files == first.deleted_files == first.unchanged_files == ()
    first_hash = dict(first.file_hashes)["calc.py"]

    unchanged = manager.index_repository(repo)
    assert unchanged.unchanged_files == ("calc.py",)
    assert unchanged.chunks[0].chunk_id == first.chunks[0].chunk_id

    source.write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    modified = manager.index_repository(repo)
    assert modified.modified_files == ("calc.py",)
    assert dict(modified.file_hashes)["calc.py"] != first_hash

    (repo / "next.py").write_text("def subtract(a, b):\n    return a - b\n", encoding="utf-8")
    added = manager.index_repository(repo)
    assert added.added_files == ("next.py",)

    source.unlink()
    deleted = manager.index_repository(repo)
    assert deleted.deleted_files == ("calc.py",)
    assert all(chunk.file_path == "next.py" for chunk in deleted.chunks)


def test_ingestion_filters_unsupported_generated_sensitive_and_binary_files(repo_env):
    settings, repo = repo_env
    (repo / "source.py").write_text("def safe():\n    return True\n", encoding="utf-8")
    (repo / "notes.txt").write_text("not supported", encoding="utf-8")
    (repo / "generated.py").write_text("# Auto-generated file\ndef generated(): pass\n")
    (repo / "secrets.json").write_text('{"token":"do not index"}')
    (repo / ".env.local").write_text("API_KEY=do-not-index")
    (repo / "leaked.py").write_text('API_KEY = "sk-live-0123456789abcdef0123456789"\n')
    (repo / "binary.py").write_bytes(b"def bad():\x00binary")
    for excluded in (".git", ".venv", "node_modules", "dist"):
        folder = repo / excluded
        folder.mkdir()
        (folder / "hidden.py").write_text("def hidden(): pass")

    result = RepositoryIngestor(settings).scan(repo)

    assert [source.file_path for source in result.files] == ["source.py"]
    assert result.skipped_files >= 6
    assert all("do not index" not in source.content for source in result.files)


def test_repository_outside_allowed_root_is_rejected(repo_env, tmp_path):
    settings, _ = repo_env
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "code.py").write_text("def outside(): pass\n")

    with pytest.raises(ValueError, match="inside an allowed"):
        RepositoryIngestor(settings).scan(outside)


def test_cannot_choose_git_metadata_as_repository_root(repo_env):
    settings, repo = repo_env
    metadata = repo / ".git"
    metadata.mkdir()

    with pytest.raises(ValueError, match="protected metadata|excluded or sensitive"):
        RepositoryIngestor(settings).scan(metadata)


def test_total_repository_and_file_count_limits_abort_scan_atomically(repo_env):
    settings, repo = repo_env
    (repo / "one.py").write_text("def one(): pass\n")
    manager = manager_for(settings)
    previous = manager.index_repository(repo)

    too_small = Settings(target_repos=settings.target_repos, max_index_repository_bytes=1)
    manager.ingestor = RepositoryIngestor(too_small)
    with pytest.raises(IndexingLimitError, match="size limit"):
        manager.index_repository(repo)
    assert manager.get_chunks(repo) == previous.chunks

    too_few_files = Settings(target_repos=settings.target_repos, max_index_files=0)
    manager.ingestor = RepositoryIngestor(too_few_files)
    with pytest.raises(IndexingLimitError, match="file-count limit"):
        manager.index_repository(repo)
    assert manager.get_chunks(repo) == previous.chunks


def test_individual_file_limit_skips_oversized_source(repo_env):
    settings, repo = repo_env
    (repo / "large.py").write_text("x" * 40, encoding="utf-8")
    small_file_limit = Settings(target_repos=settings.target_repos, max_index_file_bytes=16)

    result = RepositoryIngestor(small_file_limit).scan(repo)

    assert result.files == ()
    assert result.skipped_files == 1


def test_separate_repositories_with_same_relative_paths_have_separate_identity(repo_env):
    settings, first_repo = repo_env
    second_repo = settings.target_repos / "other"
    second_repo.mkdir()
    (first_repo / "same.py").write_text("def first(): return 1\n")
    (second_repo / "same.py").write_text("def second(): return 2\n")
    manager = manager_for(settings)

    first = manager.index_repository(first_repo)
    second = manager.index_repository(second_repo)

    assert first.repository_id != second.repository_id
    assert manager.get_chunks(first_repo)[0].symbol_name == "first"
    assert manager.get_chunks(second_repo)[0].symbol_name == "second"
    assert manager.clear_repository(first_repo)
    assert manager.get_chunks(first_repo) == ()
    assert manager.get_chunks(second_repo)


def test_chunk_parser_failure_does_not_replace_prior_snapshot(repo_env, monkeypatch):
    settings, repo = repo_env
    path = repo / "one.py"
    path.write_text("def one(): return 1\n")
    manager = manager_for(settings)
    original = manager.index_repository(repo)

    path.write_text("def one(): return 2\n")
    monkeypatch.setattr(CodeChunker, "chunk_file", lambda self, source: (_ for _ in ()).throw(
        RuntimeError("parser failed")))
    with pytest.raises(RuntimeError, match="parser failed"):
        manager.index_repository(repo)

    assert manager.get_chunks(repo) == original.chunks


@pytest.mark.skipif(os.name == "nt", reason="symlink creation can require elevated privileges")
def test_ingestion_does_not_follow_file_or_directory_symlinks(repo_env, tmp_path):
    settings, repo = repo_env
    outside = tmp_path / "secret.py"
    outside.write_text("def secret(): return 'no'\n")
    (repo / "link.py").symlink_to(outside)
    (repo / "linked-dir").symlink_to(outside.parent, target_is_directory=True)

    result = RepositoryIngestor(settings).scan(repo)

    assert result.files == ()
    assert result.skipped_files == 1
