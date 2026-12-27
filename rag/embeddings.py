"""Local embedding provider interface and pinned CodeRankEmbed implementation."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any, Protocol

from core.config import Settings, get_settings

QUERY_PREFIX = "Represent this query for searching relevant code: "


class EmbeddingProvider(Protocol):
    """Small interchangeable contract shared by indexers and semantic retrieval."""

    @property
    def dimension(self) -> int: ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_queries(self, queries: Sequence[str]) -> list[list[float]]: ...


class EmbeddingError(RuntimeError):
    """Base error for model loading and inference failures."""


class ModelLoadError(EmbeddingError):
    """Raised when the configured local model cannot be loaded."""


class EmbeddingInferenceError(EmbeddingError):
    """Raised when the model produces an unusable embedding batch."""


ModelLoader = Callable[..., Any]


class CodeRankEmbedProvider:
    """Lazy, CPU-first CodeRankEmbed provider with normalized and checked batches."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        model_name: str | None = None,
        revision: str | None = None,
        device: str | None = None,
        batch_size: int | None = None,
        torch_threads: int | None = None,
        trust_remote_code: bool | None = None,
        local_files_only: bool | None = None,
        expected_dimension: int | None = None,
        model_loader: ModelLoader | None = None,
    ):
        self.settings = settings or get_settings()
        self.model_name = model_name or self.settings.rag_embedding_model
        self.revision = revision or self.settings.rag_embedding_revision
        self.device = device or self.settings.rag_embedding_device
        self.batch_size = (self.settings.rag_embedding_batch_size
                           if batch_size is None else batch_size)
        self.torch_threads = self.settings.rag_torch_threads if torch_threads is None else torch_threads
        self.trust_remote_code = (self.settings.rag_trust_remote_code
                                  if trust_remote_code is None else trust_remote_code)
        self.local_files_only = (self.settings.rag_model_local_files_only
                                 if local_files_only is None else local_files_only)
        self.expected_dimension = expected_dimension
        self._model_loader = model_loader or _load_sentence_transformer
        self._model: Any = None
        self._dimension: int | None = None
        if not self.model_name.strip() or not self.revision.strip():
            raise ValueError("An embedding model name and pinned revision are required.")
        if self.batch_size < 1 or self.torch_threads < 1:
            raise ValueError("Embedding batch size and PyTorch thread count must be positive.")
        if expected_dimension is not None and expected_dimension < 1:
            raise ValueError("Expected embedding dimension must be positive.")

    @property
    def dimension(self) -> int:
        self._ensure_model()
        if self._dimension is None:
            raise ModelLoadError("The configured model did not report its embedding dimension.")
        return self._dimension

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._embed(texts)

    def embed_queries(self, queries: Sequence[str]) -> list[list[float]]:
        prepared = _validate_inputs(queries)
        return self._embed([QUERY_PREFIX + query for query in prepared])

    def _embed(self, texts: Sequence[str]) -> list[list[float]]:
        validated = _validate_inputs(texts)
        if not validated:
            return []
        model = self._ensure_model()
        try:
            raw = model.encode(
                list(validated),
                batch_size=self.batch_size,
                torch_threads=self.torch_threads,
                show_progress_bar=False,
                convert_to_numpy=True,
                normalize_embeddings=True,
            )
            rows = raw.tolist() if hasattr(raw, "tolist") else raw
            if rows and isinstance(rows[0], (int, float)):
                rows = [rows]
            if len(rows) != len(validated):
                raise EmbeddingInferenceError(
                    "The embedding batch returned a different number of rows."
                )
            return [self._validate_vector(row) for row in rows]
        except EmbeddingInferenceError:
            raise
        except Exception as error:  # noqa: BLE001 - vendor errors are normalized at this boundary
            raise EmbeddingInferenceError("The local embedding model failed during inference.") from error

    def _ensure_model(self) -> Any:
        if self._model is not None:
            return self._model
        try:
            model = self._model_loader(
                model_name=self.model_name,
                revision=self.revision,
                device=self.device,
                torch_threads=self.torch_threads,
                trust_remote_code=self.trust_remote_code,
                local_files_only=self.local_files_only,
            )
            getter = getattr(model, "get_embedding_dimension", None)
            if not callable(getter):
                getter = getattr(model, "get_sentence_embedding_dimension", None)
            dimension = getter() if callable(getter) else None
            if dimension is not None:
                self._check_dimension(int(dimension))
                self._dimension = int(dimension)
            self._model = model
            return model
        except ModelLoadError:
            raise
        except Exception as error:  # noqa: BLE001 - do not leak provider internals or content
            raise ModelLoadError(
                "Unable to load the configured embedding model; check its revision, local cache, "
                "network access, and the optional rag-model dependencies."
            ) from error

    def _validate_vector(self, row: Any) -> list[float]:
        try:
            vector = [float(value) for value in row]
        except (TypeError, ValueError, OverflowError) as error:
            raise EmbeddingInferenceError("The embedding model returned a malformed vector.") from error
        if not vector or any(not math.isfinite(value) for value in vector):
            raise EmbeddingInferenceError("The embedding model returned a non-finite vector.")
        self._check_dimension(len(vector))
        norm = math.sqrt(sum(value * value for value in vector))
        if not math.isfinite(norm) or norm <= 1e-12:
            raise EmbeddingInferenceError("The embedding model returned a zero-length vector.")
        if self._dimension is None:
            self._dimension = len(vector)
        return [value / norm for value in vector]

    def _check_dimension(self, dimension: int) -> None:
        if dimension < 1:
            raise EmbeddingInferenceError("The embedding dimension must be positive.")
        if self.expected_dimension is not None and dimension != self.expected_dimension:
            raise EmbeddingInferenceError("The embedding dimension differs from the configured value.")
        if self._dimension is not None and dimension != self._dimension:
            raise EmbeddingInferenceError("Embedding vectors in a batch have inconsistent dimensions.")


def _validate_inputs(texts: Sequence[str]) -> list[str]:
    if isinstance(texts, str):
        raise TypeError("Embedding inputs must be a sequence of strings, not one string.")
    values = list(texts)
    if any(not isinstance(value, str) or not value.strip() for value in values):
        raise ValueError("Embedding inputs must be non-empty strings.")
    return values


def _load_sentence_transformer(**kwargs: Any) -> Any:
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as error:
        raise ModelLoadError(
            "Sentence Transformers is missing; install PathGuard with `pip install -e .[rag-model]`."
        ) from error
    try:
        import torch
        torch.set_num_threads(int(kwargs["torch_threads"]))
        return SentenceTransformer(
            kwargs["model_name"],
            revision=kwargs["revision"],
            device=kwargs["device"],
            trust_remote_code=kwargs["trust_remote_code"],
            local_files_only=kwargs["local_files_only"],
            model_kwargs={"use_safetensors": True},
        )
    except Exception as error:  # noqa: BLE001 - converted to a stable public load error
        raise ModelLoadError("Sentence Transformers could not load the pinned model.") from error
