"""Persistent, repository-isolated Chroma storage for Phase 1 code chunks."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.paths import check_relative
from rag.models import CodeChunk


class VectorStoreError(RuntimeError):
    """Raised when local vector storage cannot be read or updated safely."""


@dataclass(frozen=True, slots=True)
class VectorHit:
    chunk: CodeChunk
    score: float


class ChromaVectorStore:
    """One persistent cosine-distance collection for exactly one repository identity."""

    def __init__(self, persist_directory: str | Path, repository_id: str, *,
                 embedding_model: str | None = None, embedding_revision: str | None = None,
                 client: Any = None):
        if not repository_id:
            raise ValueError("A repository identity is required for vector storage.")
        self.persist_directory = Path(persist_directory).expanduser().resolve()
        self.repository_id = repository_id
        self.embedding_model = embedding_model
        self.embedding_revision = embedding_revision
        digest = hashlib.sha256(repository_id.encode("utf-8")).hexdigest()[:48]
        self.collection_name = f"pg_{digest}"
        try:
            self.persist_directory.mkdir(parents=True, exist_ok=True)
            if client is None:
                import chromadb
                from chromadb.config import Settings as ChromaSettings

                client = chromadb.PersistentClient(
                    path=str(self.persist_directory),
                    settings=ChromaSettings(anonymized_telemetry=False),
                )
            self.client = client
            collection_metadata = {"hnsw:space": "cosine", "repository_id": repository_id}
            if embedding_model:
                collection_metadata["embedding_model"] = embedding_model
            if embedding_revision:
                collection_metadata["embedding_revision"] = embedding_revision
            self.collection = client.get_or_create_collection(
                name=self.collection_name,
                metadata=collection_metadata,
                embedding_function=None,
            )
            existing_metadata = self.collection.metadata or {}
            if existing_metadata.get("repository_id") not in (None, repository_id):
                raise VectorStoreError("The persistent collection belongs to another repository.")
            for key, expected in (("embedding_model", embedding_model),
                                  ("embedding_revision", embedding_revision)):
                existing = existing_metadata.get(key)
                if expected and existing not in (None, expected):
                    raise VectorStoreError(
                        "The persistent collection was created with a different embedding model."
                    )
        except VectorStoreError:
            raise
        except ImportError as error:
            raise VectorStoreError(
                "ChromaDB is missing; install PathGuard with `pip install -e .[rag]`."
            ) from error
        except Exception as error:  # noqa: BLE001 - do not leak local database contents
            raise VectorStoreError("Unable to open the persistent Chroma index.") from error

    def count(self) -> int:
        try:
            return int(self.collection.count())
        except Exception as error:  # noqa: BLE001
            raise VectorStoreError("Unable to count records in the persistent Chroma index.") from error

    def upsert(self, chunks: list[CodeChunk] | tuple[CodeChunk, ...],
               embeddings: list[list[float]] | tuple[list[float], ...]) -> None:
        if not chunks and not embeddings:
            return
        if len(chunks) != len(embeddings):
            raise ValueError("Chunk and embedding batch lengths must match.")
        ids = [chunk.chunk_id for chunk in chunks]
        if len(set(ids)) != len(ids) or any(not item for item in ids):
            raise ValueError("Chunk IDs must be non-empty and unique in an upsert batch.")
        if any(chunk.repository_id != self.repository_id for chunk in chunks):
            raise ValueError("A vector-store batch cannot contain another repository's chunks.")
        vectors = [_validated_vector(vector) for vector in embeddings]
        if vectors and len({len(vector) for vector in vectors}) != 1:
            raise ValueError("Embedding dimensions must match within a vector-store batch.")
        metadatas = []
        for chunk in chunks:
            metadata = chunk.metadata()
            metadatas.append({key: value for key, value in metadata.items() if value is not None})
        try:
            self.collection.upsert(
                ids=ids,
                embeddings=vectors,
                metadatas=metadatas,
                documents=[chunk.content for chunk in chunks],
            )
        except Exception as error:  # noqa: BLE001 - no source text in public errors
            raise VectorStoreError("Unable to persist code chunks in Chroma.") from error

    def delete(self, chunk_ids: list[str] | tuple[str, ...]) -> None:
        if not chunk_ids:
            return
        try:
            self.collection.delete(ids=list(set(chunk_ids)))
        except Exception as error:  # noqa: BLE001
            raise VectorStoreError("Unable to delete stale chunks from Chroma.") from error

    def get_all_chunks(self, *, page_size: int = 1000) -> tuple[CodeChunk, ...]:
        if page_size < 1:
            raise ValueError("page_size must be positive.")
        chunks: list[CodeChunk] = []
        offset = 0
        try:
            while True:
                result = self.collection.get(
                    where={"repository_id": self.repository_id},
                    limit=page_size,
                    offset=offset,
                    include=["documents", "metadatas"],
                )
                ids = result.get("ids") or []
                documents = result.get("documents") or []
                metadatas = result.get("metadatas") or []
                for chunk_id, document, metadata in zip(ids, documents, metadatas, strict=True):
                    chunks.append(_chunk_from_record(chunk_id, document, metadata,
                                                     self.repository_id))
                offset += len(ids)
                if len(ids) < page_size:
                    break
        except VectorStoreError:
            raise
        except Exception as error:  # noqa: BLE001
            raise VectorStoreError("Unable to restore chunks from Chroma.") from error
        return tuple(chunks)

    def embedding_for_content(self, content_hash: str) -> list[float] | None:
        """Return a same-model vector already stored for identical chunk content."""
        if not content_hash:
            return None
        try:
            result = self.collection.get(
                where={"$and": [{"repository_id": self.repository_id},
                                {"content_hash": content_hash}]},
                limit=1,
                include=["embeddings"],
            )
            vectors = result.get("embeddings")
            if vectors is None or len(vectors) == 0:
                return None
            vector = vectors[0]
            if hasattr(vector, "tolist"):
                vector = vector.tolist()
            return _validated_vector(vector)
        except Exception as error:  # noqa: BLE001
            raise VectorStoreError("Unable to read a cached embedding from Chroma.") from error

    def query(self, embedding: list[float], limit: int) -> list[VectorHit]:
        vector = _validated_vector(embedding)
        if limit < 1:
            raise ValueError("Vector retrieval limit must be positive.")
        if self.count() == 0:
            return []
        try:
            result = self.collection.query(
                query_embeddings=[vector],
                n_results=limit,
                where={"repository_id": self.repository_id},
                include=["documents", "metadatas", "distances"],
            )
            ids = (result.get("ids") or [[]])[0]
            documents = (result.get("documents") or [[]])[0]
            metadatas = (result.get("metadatas") or [[]])[0]
            distances = (result.get("distances") or [[]])[0]
            hits = []
            for chunk_id, document, metadata, distance in zip(
                ids, documents, metadatas, distances, strict=True
            ):
                chunk = _chunk_from_record(chunk_id, document, metadata, self.repository_id)
                score = 1.0 - float(distance)
                if not math.isfinite(score):
                    raise VectorStoreError("Chroma returned a non-finite distance.")
                hits.append(VectorHit(chunk, score))
            return hits
        except VectorStoreError:
            raise
        except Exception as error:  # noqa: BLE001
            raise VectorStoreError("Semantic retrieval failed in Chroma.") from error


def _validated_vector(values: list[float] | tuple[float, ...]) -> list[float]:
    try:
        vector = [float(value) for value in values]
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("Embedding vectors must contain numeric values.") from error
    if not vector or any(not math.isfinite(value) for value in vector):
        raise ValueError("Embedding vectors must be non-empty and finite.")
    return vector


def _chunk_from_record(chunk_id: str, document: str, metadata: dict[str, Any],
                       repository_id: str) -> CodeChunk:
    try:
        if metadata.get("repository_id") != repository_id:
            raise ValueError("Stored repository identity does not match this collection.")
        safe_path = check_relative(str(metadata["file_path"]))
        start_line = int(metadata["start_line"])
        end_line = int(metadata["end_line"])
        if start_line < 1 or end_line < start_line:
            raise ValueError("Stored source line range is invalid.")
        if metadata.get("chunk_id", chunk_id) != chunk_id:
            raise ValueError("Stored chunk identity does not match its record ID.")
        return CodeChunk(
            chunk_id=str(chunk_id),
            repository_id=repository_id,
            file_path=safe_path.as_posix(),
            language=str(metadata["language"]),
            symbol_name=(str(metadata["symbol_name"])
                         if metadata.get("symbol_name") is not None else None),
            start_line=start_line,
            end_line=end_line,
            content=str(document),
            content_hash=str(metadata["content_hash"]),
            file_hash=str(metadata["file_hash"]),
            parser_status=str(metadata["parser_status"]),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise VectorStoreError("Stored chunk metadata is incomplete or invalid.") from error
