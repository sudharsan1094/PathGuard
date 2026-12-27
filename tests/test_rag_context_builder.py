from __future__ import annotations

from rag.context_builder import ContextBuilder, SurroundingExcerpt
from rag.retriever import RetrievalResult


def result(
    chunk_id="chunk-a",
    *,
    path="src/auth.py",
    symbol="decode_token",
    start=10,
    end=12,
    content="def decode_token(token):\n    return token\n",
    score=0.03,
):
    return RetrievalResult(
        chunk_id=chunk_id,
        repository_id="repo-a",
        file_path=path,
        language="python",
        symbol_name=symbol,
        start_line=start,
        end_line=end,
        content=content,
        semantic_score=0.8,
        keyword_score=2.0,
        reciprocal_rank_score=score,
        semantic_rank=1,
        keyword_rank=1,
    )


def test_context_ranks_deduplicates_and_preserves_source_metadata():
    lower = result("chunk-b", path="src/cache.py", symbol="invalidate_cache", score=0.01)
    higher = result(score=0.04)
    duplicate = result(score=0.02)

    context = ContextBuilder(max_tokens=2_000).build([lower, higher, duplicate])

    assert [chunk.chunk_id for chunk in context.chunks] == ["chunk-a", "chunk-b"]
    assert context.chunks[0].file_path == "src/auth.py"
    assert context.chunks[0].symbol_name == "decode_token"
    assert (context.chunks[0].start_line, context.chunks[0].end_line) == (10, 12)
    assert context.chunks[0].semantic_score == 0.8
    assert context.chunks[0].keyword_score == 2.0
    assert context.to_prompt_payload()["chunks"][0]["content"] == higher.content


def test_context_token_budget_truncates_oversized_chunks_without_losing_location():
    source = result(
        content="".join(f"    value_{number} = {number}\n" for number in range(100)),
        start=20,
        end=119,
    )

    context = ContextBuilder(max_tokens=620, token_counter=len).build([source])

    assert context.chunks
    assert context.used_tokens <= context.token_budget
    assert context.chunks[0].content_truncated
    assert "chunk excerpt truncated" in context.chunks[0].content
    assert (context.chunks[0].start_line, context.chunks[0].end_line) == (20, 119)


def test_context_includes_optional_surrounding_source_when_budget_allows():
    preceding = SurroundingExcerpt(8, 9, "before_one()\nbefore_two()")
    following = SurroundingExcerpt(13, 14, "after_one()\nafter_two()")

    context = ContextBuilder(max_tokens=2_000).build(
        [result()], surrounding_reader=lambda _: (preceding, following),
    )

    assert context.chunks[0].preceding == preceding
    assert context.chunks[0].following == following
    assert context.to_prompt_payload()["chunks"][0]["preceding"]["start_line"] == 8


def test_context_empty_results_are_supported():
    context = ContextBuilder().build([])

    assert context.chunks == ()
    assert context.to_prompt_payload() == {"chunks": []}


def test_context_rejects_unsafe_source_paths():
    try:
        ContextBuilder().build([result(path="../.env")])
    except ValueError as error:
        assert "relative path" in str(error) or "traversal" in str(error)
    else:
        raise AssertionError("unsafe source path should be rejected")
