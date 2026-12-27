from __future__ import annotations

import pytest

from rag.embeddings import (
    QUERY_PREFIX,
    CodeRankEmbedProvider,
    EmbeddingInferenceError,
    ModelLoadError,
)


class FakeModel:
    def __init__(self, rows=None, dimension=3):
        self.rows = [[3.0, 4.0, 0.0]] if rows is None else rows
        self.dimension = dimension
        self.calls = []

    def get_sentence_embedding_dimension(self):
        return self.dimension

    def encode(self, texts, **kwargs):
        self.calls.append((texts, kwargs))
        return self.rows


def test_model_load_is_lazy_and_document_batch_is_normalized():
    model = FakeModel(rows=[[3, 4, 0], [0, 0, 2]])
    loaded = []
    provider = CodeRankEmbedProvider(
        model_loader=lambda **kwargs: (loaded.append(kwargs) or model),
        revision="pinned-revision",
        batch_size=2,
    )

    assert loaded == []
    vectors = provider.embed_documents(["def add(a, b): return a + b", "class User: pass"])

    assert len(loaded) == 1
    assert loaded[0]["revision"] == "pinned-revision"
    assert loaded[0]["device"] == "cpu"
    assert loaded[0]["torch_threads"] == 4
    assert vectors == [[0.6, 0.8, 0.0], [0.0, 0.0, 1.0]]
    assert model.calls[0][1]["batch_size"] == 2
    assert model.calls[0][1]["normalize_embeddings"] is True
    assert provider.dimension == 3


def test_query_batch_uses_code_retrieval_instruction_prefix():
    model = FakeModel(rows=[[1.0, 1.0, 0.0], [0.0, 2.0, 0.0]])
    provider = CodeRankEmbedProvider(model_loader=lambda **_: model)

    vectors = provider.embed_queries(["find the factorial helper", "invalid JWT signature"])

    assert [text for text in model.calls[0][0]] == [
        QUERY_PREFIX + "find the factorial helper",
        QUERY_PREFIX + "invalid JWT signature",
    ]
    assert len(vectors) == 2
    assert all(abs(sum(value * value for value in row) - 1.0) < 1e-6 for row in vectors)


def test_empty_batches_do_not_load_the_model():
    loaded = []
    provider = CodeRankEmbedProvider(model_loader=lambda **kwargs: loaded.append(kwargs))

    assert provider.embed_documents([]) == []
    assert provider.embed_queries([]) == []
    assert loaded == []


def test_model_load_failure_has_actionable_boundary_error():
    def fail_loader(**_):
        raise OSError("private cache path")

    provider = CodeRankEmbedProvider(model_loader=fail_loader)

    with pytest.raises(ModelLoadError, match="Unable to load") as raised:
        provider.embed_documents(["code"])
    assert "private cache path" not in str(raised.value)


@pytest.mark.parametrize("rows", [[], [[0.0, 0.0, 0.0]], [[float("nan"), 1.0]], [[1.0, 2.0]]])
def test_invalid_or_inconsistent_model_output_is_rejected(rows):
    model = FakeModel(rows=rows)
    provider = CodeRankEmbedProvider(model_loader=lambda **_: model)

    with pytest.raises(EmbeddingInferenceError):
        provider.embed_documents(["sample"])


def test_wrong_batch_count_and_invalid_input_are_rejected():
    model = FakeModel(rows=[[1.0, 0.0, 0.0]])
    provider = CodeRankEmbedProvider(model_loader=lambda **_: model)

    with pytest.raises(EmbeddingInferenceError, match="different number"):
        provider.embed_documents(["first", "second"])
    with pytest.raises(ValueError, match="non-empty strings"):
        provider.embed_documents([""])
    with pytest.raises(TypeError, match="sequence of strings"):
        provider.embed_queries("one string")
