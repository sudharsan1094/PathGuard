"""Build bounded, source-located context from hybrid retrieval results."""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from core.paths import check_relative
from rag.retriever import RetrievalResult


@dataclass(frozen=True, slots=True)
class SurroundingExcerpt:
    """A small neighboring source range returned by a path-validated reader."""

    start_line: int
    end_line: int
    content: str


@dataclass(frozen=True, slots=True)
class ContextChunk:
    """One selected retrieval result with explicit source and optional surrounding lines."""

    chunk_id: str
    file_path: str
    language: str
    symbol_name: str | None
    start_line: int
    end_line: int
    content: str
    content_truncated: bool
    reciprocal_rank_score: float
    semantic_score: float | None
    keyword_score: float | None
    preceding: SurroundingExcerpt | None = None
    following: SurroundingExcerpt | None = None

    def to_payload(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "file_path": self.file_path,
            "language": self.language,
            "symbol_name": self.symbol_name,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "content": self.content,
            "content_truncated": self.content_truncated,
            "reciprocal_rank_score": self.reciprocal_rank_score,
            "semantic_score": self.semantic_score,
            "keyword_score": self.keyword_score,
            "preceding": _excerpt_payload(self.preceding),
            "following": _excerpt_payload(self.following),
        }


@dataclass(frozen=True, slots=True)
class BuiltContext:
    """A bounded collection of retrieved chunks ready for a separate LLM payload field."""

    chunks: tuple[ContextChunk, ...]
    token_budget: int
    used_tokens: int

    def to_prompt_payload(self) -> dict:
        """Keep source text under an explicit data key, away from system instructions."""

        return {"chunks": [chunk.to_payload() for chunk in self.chunks]}


SurroundingReader = Callable[
    [RetrievalResult], tuple[SurroundingExcerpt | None, SurroundingExcerpt | None]
]
TokenCounter = Callable[[str], int]


class ContextBuilder:
    """Rank, validate, deduplicate, and budget retrieved chunks for an LLM request."""

    def __init__(self, max_tokens: int = 6_000, max_chunks: int = 10,
                 token_counter: TokenCounter | None = None):
        if max_tokens < 1 or max_chunks < 1:
            raise ValueError("Context token and chunk limits must be positive.")
        self.max_tokens = max_tokens
        self.max_chunks = max_chunks
        self.token_counter = token_counter or _estimate_tokens

    def build(self, results: Sequence[RetrievalResult], *,
              surrounding_reader: SurroundingReader | None = None) -> BuiltContext:
        ranked = sorted(
            enumerate(results),
            key=lambda pair: (-pair[1].reciprocal_rank_score, pair[0]),
        )
        selected: list[ContextChunk] = []
        seen_ids: set[str] = set()
        seen_locations: set[tuple[str, str, int, int, str]] = set()

        for _, result in ranked:
            if len(selected) >= self.max_chunks:
                break
            if (not result.chunk_id or not result.content.strip()
                    or not math.isfinite(result.reciprocal_rank_score)
                    or result.reciprocal_rank_score <= 0):
                continue
            if result.chunk_id in seen_ids:
                continue
            safe_path = check_relative(result.file_path).as_posix()
            location = (result.repository_id, safe_path, result.start_line,
                        result.end_line, result.content)
            if location in seen_locations:
                continue

            normalized = result if safe_path == result.file_path else RetrievalResult(
                chunk_id=result.chunk_id,
                repository_id=result.repository_id,
                file_path=safe_path,
                language=result.language,
                symbol_name=result.symbol_name,
                start_line=result.start_line,
                end_line=result.end_line,
                content=result.content,
                semantic_score=result.semantic_score,
                keyword_score=result.keyword_score,
                reciprocal_rank_score=result.reciprocal_rank_score,
                semantic_rank=result.semantic_rank,
                keyword_rank=result.keyword_rank,
            )
            preceding, following = self._read_surrounding(normalized, surrounding_reader)
            candidate = _context_chunk(normalized, preceding, following)

            trial = selected + [candidate]
            if self._fits(trial):
                selected.append(candidate)
            else:
                # The retrieved declaration is more valuable than optional neighboring lines.
                candidate = _context_chunk(normalized, None, None)
                trial = selected + [candidate]
                if self._fits(trial):
                    selected.append(candidate)
                else:
                    truncated = self._fit_truncated(selected, normalized)
                    if truncated is None:
                        continue
                    selected.append(truncated)
            seen_ids.add(result.chunk_id)
            seen_locations.add(location)

        payload = _serialize(selected)
        used_tokens = self.token_counter(payload)
        return BuiltContext(tuple(selected), self.max_tokens, used_tokens)

    def _read_surrounding(
        self, result: RetrievalResult, reader: SurroundingReader | None
    ) -> tuple[SurroundingExcerpt | None, SurroundingExcerpt | None]:
        if reader is None:
            return None, None
        try:
            preceding, following = reader(result)
        except Exception:  # noqa: BLE001 - optional context must not break safe retrieval
            return None, None
        if preceding is not None and (
            preceding.start_line < 1 or preceding.end_line < preceding.start_line
            or preceding.end_line >= result.start_line or not preceding.content.strip()
        ):
            preceding = None
        if following is not None and (
            following.start_line <= result.end_line or following.end_line < following.start_line
            or not following.content.strip()
        ):
            following = None
        return preceding, following

    def _fits(self, chunks: list[ContextChunk]) -> bool:
        return self.token_counter(_serialize(chunks)) <= self.max_tokens

    def _fit_truncated(
        self, selected: list[ContextChunk], result: RetrievalResult
    ) -> ContextChunk | None:
        lines = result.content.splitlines(keepends=True)
        if not lines:
            return None

        low, high = 1, len(lines)
        best: ContextChunk | None = None
        while low <= high:
            count = (low + high) // 2
            content = "".join(lines[:count]).rstrip()
            truncated = count < len(lines)
            if truncated:
                content = f"{content}\n[chunk excerpt truncated]"
            candidate = _context_chunk(result, None, None, content, truncated)
            if self._fits(selected + [candidate]):
                best = candidate
                low = count + 1
            else:
                high = count - 1

        if best is not None:
            return best

        # A single long source line can exceed the remaining budget; cut only at a character edge.
        line = lines[0].rstrip()
        low, high = 1, len(line)
        while low <= high:
            count = (low + high) // 2
            content = f"{line[:count]}…[chunk excerpt truncated]"
            candidate = _context_chunk(result, None, None, content, True)
            if self._fits(selected + [candidate]):
                best = candidate
                low = count + 1
            else:
                high = count - 1
        return best


def _context_chunk(
    result: RetrievalResult,
    preceding: SurroundingExcerpt | None,
    following: SurroundingExcerpt | None,
    content: str | None = None,
    truncated: bool = False,
) -> ContextChunk:
    return ContextChunk(
        chunk_id=result.chunk_id,
        file_path=result.file_path,
        language=result.language,
        symbol_name=result.symbol_name,
        start_line=result.start_line,
        end_line=result.end_line,
        content=result.content if content is None else content,
        content_truncated=truncated,
        reciprocal_rank_score=result.reciprocal_rank_score,
        semantic_score=result.semantic_score,
        keyword_score=result.keyword_score,
        preceding=preceding,
        following=following,
    )


def _excerpt_payload(excerpt: SurroundingExcerpt | None) -> dict | None:
    if excerpt is None:
        return None
    return {
        "start_line": excerpt.start_line,
        "end_line": excerpt.end_line,
        "content": excerpt.content,
    }


def _serialize(chunks: Sequence[ContextChunk]) -> str:
    return json.dumps(
        {"chunks": [chunk.to_payload() for chunk in chunks]},
        ensure_ascii=False,
        separators=(",", ":"),
    )


def _estimate_tokens(text: str) -> int:
    """Conservative-ish default estimate; callers may inject a provider-specific tokenizer."""

    return math.ceil(len(text) / 4)
