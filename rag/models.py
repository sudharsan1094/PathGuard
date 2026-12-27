"""Structured source and chunk metadata shared by the Phase 1 indexing components."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SourceFile:
    """A validated UTF-8 source file, represented without an absolute path."""

    repository_id: str
    file_path: str
    language: str
    content: str
    content_hash: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class CodeChunk:
    """A source fragment with stable identity and one-based, inclusive source lines."""

    chunk_id: str
    repository_id: str
    file_path: str
    language: str
    symbol_name: str | None
    start_line: int
    end_line: int
    content: str
    content_hash: str
    file_hash: str
    parser_status: str

    def metadata(self) -> dict[str, str | int | None]:
        """Return source metadata suitable for a later vector-store document record."""

        return {
            "chunk_id": self.chunk_id,
            "repository_id": self.repository_id,
            "file_path": self.file_path,
            "language": self.language,
            "symbol_name": self.symbol_name,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "content_hash": self.content_hash,
            "file_hash": self.file_hash,
            "parser_status": self.parser_status,
        }
