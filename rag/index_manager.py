"""Incremental in-process index snapshots keyed by validated repository identity."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from threading import RLock

from core.config import Settings
from core.paths import check_relative, validate_repo
from rag.chunker import CodeChunker
from rag.ingestion import RepositoryIngestor, repository_identity
from rag.models import CodeChunk


@dataclass(frozen=True, slots=True)
class _IndexedFile:
    content_hash: str
    chunks: tuple[CodeChunk, ...]


@dataclass(frozen=True, slots=True)
class IndexUpdate:
    """One atomic index refresh, including change lists and the resulting chunk snapshot."""

    repository_id: str
    added_files: tuple[str, ...]
    modified_files: tuple[str, ...]
    deleted_files: tuple[str, ...]
    unchanged_files: tuple[str, ...]
    upsert_chunks: tuple[CodeChunk, ...]
    delete_chunk_ids: tuple[str, ...]
    file_hashes: tuple[tuple[str, str], ...]
    chunks: tuple[CodeChunk, ...]
    scanned_files: int
    skipped_files: int
    total_bytes: int


class IndexManager:
    """Create incremental snapshots without embeddings or persistent vector storage.

    The repository's previous snapshot is replaced only after scanning and chunking complete,
    so path validation or parser failures do not partially discard a usable index.
    """

    def __init__(
        self,
        ingestor: RepositoryIngestor | None = None,
        chunker: CodeChunker | None = None,
        *,
        settings: Settings | None = None,
    ):
        self.ingestor = ingestor or RepositoryIngestor(settings)
        self.chunker = chunker or CodeChunker(self.ingestor.settings)
        self._repositories: dict[str, dict[str, _IndexedFile]] = {}
        self._lock = RLock()

    def index_repository(self, repo_path: str | Path) -> IndexUpdate:
        """Scan and chunk a validated repository, reusing chunks for identical file hashes."""

        with self._lock:
            scan = self.ingestor.scan(repo_path)
            previous = self._repositories.get(scan.repository_id, {})
            current: dict[str, _IndexedFile] = {}
            added: list[str] = []
            modified: list[str] = []
            unchanged: list[str] = []
            upsert_chunks: list[CodeChunk] = []
            delete_chunk_ids: list[str] = []

            for source in scan.files:
                old = previous.get(source.file_path)
                if old is not None and old.content_hash == source.content_hash:
                    current[source.file_path] = old
                    unchanged.append(source.file_path)
                else:
                    if old is not None:
                        delete_chunk_ids.extend(chunk.chunk_id for chunk in old.chunks)
                    chunks = self.chunker.chunk_file(source)
                    current[source.file_path] = _IndexedFile(
                        content_hash=source.content_hash,
                        chunks=chunks,
                    )
                    upsert_chunks.extend(chunks)
                    (modified if old is not None else added).append(source.file_path)

            deleted = sorted(previous.keys() - current.keys())
            for file_path in deleted:
                delete_chunk_ids.extend(
                    chunk.chunk_id for chunk in previous[file_path].chunks
                )
            active_chunk_ids = {chunk.chunk_id for chunk in upsert_chunks}
            stale_chunk_ids = sorted(set(delete_chunk_ids) - active_chunk_ids)
            # Commit only after all file processing succeeds.
            self._repositories[scan.repository_id] = current
            chunks = tuple(
                chunk
                for file_path in sorted(current)
                for chunk in current[file_path].chunks
            )
            return IndexUpdate(
                repository_id=scan.repository_id,
                added_files=tuple(added),
                modified_files=tuple(modified),
                deleted_files=tuple(deleted),
                unchanged_files=tuple(unchanged),
                upsert_chunks=tuple(upsert_chunks),
                delete_chunk_ids=tuple(stale_chunk_ids),
                file_hashes=tuple((path, current[path].content_hash) for path in sorted(current)),
                chunks=chunks,
                scanned_files=scan.scanned_files,
                skipped_files=scan.skipped_files,
                total_bytes=scan.total_bytes,
            )

    def restore_snapshot(self, repo_path: str | Path, chunks: tuple[CodeChunk, ...]) -> int:
        """Restore per-file hashes from persistent chunks before the next incremental scan."""

        repo = validate_repo(repo_path, self.ingestor.settings)
        repo_id = repository_identity(repo)
        grouped: dict[str, list[CodeChunk]] = {}
        hashes: dict[str, str] = {}
        for chunk in chunks:
            if chunk.repository_id != repo_id:
                raise ValueError("Stored chunks belong to another repository.")
            safe_path = check_relative(chunk.file_path)
            if any(part.casefold() in {".git", ".env"} or part.casefold().startswith(".env.")
                   for part in safe_path.parts):
                raise ValueError("Stored chunk path points into protected repository data.")
            file_path = safe_path.as_posix()
            previous_hash = hashes.setdefault(file_path, chunk.file_hash)
            if previous_hash != chunk.file_hash:
                raise ValueError("Stored chunks contain inconsistent file hashes.")
            grouped.setdefault(file_path, []).append(chunk)
        snapshot = {
            file_path: _IndexedFile(
                content_hash=hashes[file_path],
                chunks=tuple(sorted(file_chunks, key=lambda item: (item.start_line, item.end_line,
                                                                    item.chunk_id))),
            )
            for file_path, file_chunks in grouped.items()
        }
        with self._lock:
            self._repositories[repo_id] = snapshot
        return len(snapshot)

    def get_chunks(self, repo_path: str | Path) -> tuple[CodeChunk, ...]:
        """Return the last complete snapshot for an allowed repository."""

        repo = validate_repo(repo_path, self.ingestor.settings)
        with self._lock:
            files = self._repositories.get(repository_identity(repo), {})
            return tuple(chunk for path in sorted(files) for chunk in files[path].chunks)

    def clear_repository(self, repo_path: str | Path) -> bool:
        """Drop one allowed repository's in-memory snapshot without affecting other indexes."""

        repo = validate_repo(repo_path, self.ingestor.settings)
        with self._lock:
            return self._repositories.pop(repository_identity(repo), None) is not None
