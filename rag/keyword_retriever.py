"""Incremental Okapi BM25 retrieval over code, symbols, paths and error strings."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from rag.models import CodeChunk

_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z_0-9]*|[0-9]+")
_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


@dataclass(frozen=True, slots=True)
class KeywordHit:
    chunk: CodeChunk
    score: float


class BM25KeywordRetriever:
    """Postings-based BM25Okapi variant with incremental add, replace and delete."""

    def __init__(self, repository_id: str, *, k1: float = 1.5, b: float = 0.75,
                 max_query_chars: int = 2048):
        if not repository_id:
            raise ValueError("A repository identity is required for keyword retrieval.")
        if k1 <= 0 or not 0 <= b <= 1:
            raise ValueError("BM25 parameters require k1 > 0 and 0 <= b <= 1.")
        if max_query_chars < 1:
            raise ValueError("Maximum query length must be positive.")
        self.repository_id = repository_id
        self.k1 = k1
        self.b = b
        self.max_query_chars = max_query_chars
        self._chunks: dict[str, CodeChunk] = {}
        self._frequencies: dict[str, Counter[str]] = {}
        self._lengths: dict[str, int] = {}
        self._postings: dict[str, dict[str, int]] = {}
        self._total_length = 0

    @property
    def size(self) -> int:
        return len(self._chunks)

    def add(self, chunks: list[CodeChunk] | tuple[CodeChunk, ...]) -> None:
        ids: set[str] = set()
        for chunk in chunks:
            if chunk.repository_id != self.repository_id:
                raise ValueError("A keyword index cannot contain another repository's chunks.")
            if chunk.chunk_id in ids:
                raise ValueError("Chunk IDs must be unique in an add batch.")
            ids.add(chunk.chunk_id)

        for chunk in chunks:
            self.remove((chunk.chunk_id,))
            text = " ".join((chunk.content, chunk.file_path, chunk.symbol_name or "",
                             chunk.language))
            frequencies = Counter(tokenize(text))
            self._chunks[chunk.chunk_id] = chunk
            self._frequencies[chunk.chunk_id] = frequencies
            document_length = sum(frequencies.values())
            self._lengths[chunk.chunk_id] = document_length
            self._total_length += document_length
            for term, count in frequencies.items():
                self._postings.setdefault(term, {})[chunk.chunk_id] = count

    def remove(self, chunk_ids: list[str] | tuple[str, ...]) -> None:
        for chunk_id in set(chunk_ids):
            self._chunks.pop(chunk_id, None)
            frequencies = self._frequencies.pop(chunk_id, None)
            if frequencies is None:
                continue
            self._total_length -= self._lengths.pop(chunk_id, 0)
            for term in frequencies:
                posting = self._postings.get(term)
                if posting is None:
                    continue
                posting.pop(chunk_id, None)
                if not posting:
                    self._postings.pop(term, None)

    def replace_all(self, chunks: list[CodeChunk] | tuple[CodeChunk, ...]) -> None:
        self._chunks.clear()
        self._frequencies.clear()
        self._lengths.clear()
        self._postings.clear()
        self._total_length = 0
        self.add(chunks)

    def search(self, query: str, limit: int = 10) -> list[KeywordHit]:
        terms = set(tokenize(_validate_query(query, self.max_query_chars)))
        if limit < 1:
            raise ValueError("Keyword retrieval limit must be positive.")
        if not terms or not self._chunks:
            return []

        document_count = len(self._chunks)
        average_length = self._total_length / document_count if document_count else 0.0
        if average_length <= 0:
            return []
        scores: dict[str, float] = {}
        for term in terms:
            posting = self._postings.get(term)
            if not posting:
                continue
            frequency = len(posting)
            inverse_document_frequency = math.log(
                1.0 + (document_count - frequency + 0.5) / (frequency + 0.5)
            )
            for chunk_id, term_frequency in posting.items():
                document_length = self._lengths[chunk_id]
                denominator = term_frequency + self.k1 * (
                    1.0 - self.b + self.b * document_length / average_length
                )
                scores[chunk_id] = scores.get(chunk_id, 0.0) + inverse_document_frequency * (
                    term_frequency * (self.k1 + 1.0) / denominator
                )

        ranked = sorted(
            ((self._chunks[chunk_id], score) for chunk_id, score in scores.items()),
            key=lambda pair: (-pair[1], pair[0].file_path, pair[0].start_line, pair[0].chunk_id),
        )
        return [KeywordHit(chunk, float(score)) for chunk, score in ranked[:limit]]


def tokenize(text: str) -> list[str]:
    """Keep whole identifiers while also splitting snake_case and camelCase components."""

    result: list[str] = []
    for match in _IDENTIFIER.finditer(text):
        identifier = match.group(0)
        result.append(identifier.casefold())
        for component in identifier.split("_"):
            if not component:
                continue
            result.extend(part.casefold() for part in _CAMEL_BOUNDARY.split(component) if part)
    return result


def _validate_query(query: str, max_chars: int) -> str:
    if not isinstance(query, str):
        raise TypeError("Retrieval query must be a string.")
    if not query.strip() or "\x00" in query:
        raise ValueError("Retrieval query must contain searchable text.")
    if len(query) > max_chars:
        raise ValueError("Retrieval query exceeds the configured length limit.")
    if not tokenize(query):
        raise ValueError("Retrieval query does not contain searchable tokens.")
    return query
