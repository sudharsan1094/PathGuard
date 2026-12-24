from __future__ import annotations

from rag.keyword_retriever import BM25KeywordRetriever, tokenize
from rag.models import CodeChunk


def chunk(chunk_id: str, path: str, symbol: str, content: str, repo: str = "repo-a"):
    return CodeChunk(
        chunk_id=chunk_id,
        repository_id=repo,
        file_path=path,
        language="python",
        symbol_name=symbol,
        start_line=3,
        end_line=8,
        content=content,
        content_hash=f"content-{chunk_id}",
        file_hash=f"file-{path}",
        parser_status="tree_sitter",
    )


def test_tokenizer_preserves_full_identifiers_and_splits_components():
    tokens = tokenize("refresh_sessionCookie HTTPRequestError")

    assert "refresh_sessioncookie" in tokens
    assert {"refresh", "session", "cookie", "httprequesterror", "http", "request", "error"} <= set(tokens)


def test_bm25_finds_exact_identifier_path_and_error_message():
    retriever = BM25KeywordRetriever("repo-a")
    retriever.add((
        chunk("cookie", "src/auth/session.py", "refresh_session_cookie",
              "def refresh_session_cookie(): return session_cookie"),
        chunk("error", "src/http/errors.py", "invalid_bearer_token",
              'raise ValueError("invalid bearer token signature")'),
        chunk("cache", "src/cache/profile.py", "invalidate_profile_cache",
              "def invalidate_profile_cache(user_id): return True"),
    ))

    assert retriever.search("refresh_session_cookie")[0].chunk.chunk_id == "cookie"
    assert retriever.search("src/cache/profile.py")[0].chunk.chunk_id == "cache"
    assert retriever.search("invalid bearer token signature")[0].chunk.chunk_id == "error"


def test_bm25_updates_and_removes_old_terms_incrementally():
    retriever = BM25KeywordRetriever("repo-a")
    old = chunk("stable-id", "src/auth/session.py", "refresh_old_token", "refresh old token")
    updated = chunk("stable-id", "src/auth/session.py", "refresh_new_token", "refresh new token")
    retriever.add((old,))
    assert retriever.search("old_token")

    retriever.add((updated,))

    assert retriever.search("old") == []
    assert retriever.search("new_token")[0].chunk.symbol_name == "refresh_new_token"
    assert retriever.size == 1
    retriever.remove(("stable-id",))
    assert retriever.size == 0


def test_empty_index_and_invalid_queries_are_handled():
    retriever = BM25KeywordRetriever("repo-a")
    assert retriever.search("missing symbol") == []
    for bad in ("", "   ", "!!!", "bad\x00query", "x" * 2049):
        try:
            retriever.search(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid query should have been rejected")


def test_repository_identity_is_enforced():
    retriever = BM25KeywordRetriever("repo-a")
    try:
        retriever.add((chunk("other", "secret.py", "other", "text", repo="repo-b"),))
    except ValueError as error:
        assert "another repository" in str(error)
    else:
        raise AssertionError("cross-repository chunks should have been rejected")
