"""Measure semantic, BM25 and hybrid retrieval on the checked-in smoke dataset."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.config import Settings  # noqa: E402
from rag.embeddings import CodeRankEmbedProvider  # noqa: E402
from rag.keyword_retriever import BM25KeywordRetriever  # noqa: E402
from rag.models import CodeChunk  # noqa: E402
from rag.retriever import HybridRetriever  # noqa: E402
from rag.vector_store import ChromaVectorStore  # noqa: E402


DATASET_PATH = PROJECT_ROOT / "benchmarks" / "rag_retrieval_eval.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Optional JSON file for measured results.")
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH,
                        help="Labeled JSON dataset; multi-repository cases name a repository_id.")
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    default_repository_id = "pathguard-rag-eval-v1"
    chunks = [_chunk(item.get("repository_id", default_repository_id), item)
              for item in dataset["chunks"]]
    by_repository: dict[str, list[Any]] = {}
    for chunk in chunks:
        by_repository.setdefault(chunk.repository_id, []).append(chunk)
    settings = Settings(
        rag_retrieval_top_k=3,
        rag_retrieval_candidate_k=max(3, len(chunks)),
        rag_model_local_files_only=True,
    )
    provider = CodeRankEmbedProvider(settings)

    model_load_started = time.perf_counter()
    embedding_dimension = provider.dimension
    model_load_seconds = time.perf_counter() - model_load_started
    embed_started = time.perf_counter()
    vectors = provider.embed_documents([chunk.content for chunk in chunks])
    embedding_seconds = time.perf_counter() - embed_started
    query_totals: dict[str, list[float]] = {"semantic": [], "keyword": [], "hybrid": []}
    per_query: list[dict[str, Any]] = []
    peak_rss_bytes = 0
    try:
        import psutil
        process = psutil.Process()
        peak_rss_bytes = process.memory_info().rss
    except ImportError:
        process = None

    with tempfile.TemporaryDirectory(prefix="pathguard-rag-eval-") as temp_dir:
        client = chromadb.EphemeralClient(settings=ChromaSettings(anonymized_telemetry=False))
        retrievers = {}
        vector_by_id = {}
        keyword_by_id = {}
        for repository_id, repository_chunks in by_repository.items():
            store = ChromaVectorStore(
                temp_dir, repository_id, embedding_model=provider.model_name,
                embedding_revision=provider.revision, client=client)
            selected_vectors = [vectors[chunks.index(chunk)] for chunk in repository_chunks]
            store.upsert(repository_chunks, selected_vectors)
            keyword = BM25KeywordRetriever(repository_id, max_query_chars=settings.rag_max_query_chars)
            keyword.add(repository_chunks)
            retrievers[repository_id] = HybridRetriever(store, keyword, provider, settings=settings)
            vector_by_id[repository_id] = store
            keyword_by_id[repository_id] = keyword

        for case in dataset["queries"]:
            query = case["query"]
            repository_id = case.get("repository_id", default_repository_id)
            if repository_id not in retrievers:
                raise ValueError(f"Query references unknown repository_id: {repository_id}")
            retriever = retrievers[repository_id]
            timings: dict[str, float] = {}

            started = time.perf_counter()
            semantic_hits = retriever.semantic_search(query, limit=len(chunks))
            timings["semantic"] = time.perf_counter() - started
            started = time.perf_counter()
            keyword_hits = retriever.keyword_search(query, limit=len(chunks))
            timings["keyword"] = time.perf_counter() - started
            started = time.perf_counter()
            hybrid_hits = retriever.search(query, top_k=3, candidate_k=len(chunks))
            timings["hybrid"] = time.perf_counter() - started
            if process is not None:
                peak_rss_bytes = max(peak_rss_bytes, process.memory_info().rss)

            candidates = {
                "semantic": [hit.chunk for hit in semantic_hits],
                "keyword": [hit.chunk for hit in keyword_hits],
                "hybrid": hybrid_hits,
            }
            methods: dict[str, Any] = {}
            for method, results in candidates.items():
                expected_rank = _expected_rank(results, case["expected"])
                refs = [
                    {"file_path": item.file_path, "symbol_name": item.symbol_name}
                    for item in results[:3]
                ]
                methods[method] = {
                    "expected_rank": expected_rank,
                    "hit_at_1": expected_rank == 1,
                    "hit_at_3": expected_rank is not None and expected_rank <= 3,
                    "top_3": refs,
                    "query_seconds": round(timings[method], 6),
                }
                query_totals[method].append(timings[method])
            per_query.append({"query": query, "repository_id": repository_id,
                              "bug_family": case.get("bug_family"),
                              "split": case.get("split", "all"),
                              "expected": case["expected"], "methods": methods})

    summary = {
        "dataset": dataset["name"],
        "model": provider.model_name,
        "revision": provider.revision,
        "device": provider.device,
        "python": platform.python_version(),
        "chunks": len(chunks),
        "queries": len(per_query),
        "embedding_dimension": embedding_dimension,
        "batch_size": provider.batch_size,
        "torch_threads": provider.torch_threads,
        "cached_model_load_seconds": round(model_load_seconds, 6),
        "document_embedding_seconds": round(embedding_seconds, 6),
        "document_embeddings_per_second": round(len(chunks) / embedding_seconds, 3),
        "repositories": len(by_repository),
        "peak_observed_rss_mib": round(peak_rss_bytes / (1024 * 1024), 1) if peak_rss_bytes else None,
        "estimated_query_input_tokens_total": sum(max(1, (len(item["query"]) + 3) // 4)
                                                   for item in per_query),
        "by_split": {
            split: {
                method: _aggregate([case for case in per_query if case["split"] == split],
                                   method,
                                   [case["methods"][method]["query_seconds"]
                                    for case in per_query if case["split"] == split])
                for method in query_totals
            }
            for split in sorted({item["split"] for item in per_query})
        },
        "methods": {
            method: _aggregate(per_query, method, query_totals[method])
            for method in query_totals
        },
        "per_query": per_query,
        "limitations": [
            "The corpus is synthetic and contains only a few hand-written chunks.",
            "The result measures this retrieval stack and machine only; it is not a production recall or latency guarantee.",
        ],
    }
    serialized = json.dumps(summary, indent=2, ensure_ascii=False)
    print(serialized)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized + "\n", encoding="utf-8")
    return 0


def _chunk(repository_id: str, item: dict[str, Any]) -> CodeChunk:
    content = item["content"]
    file_hash = hashlib.sha256((item["file_path"] + "\0" + content).encode()).hexdigest()
    chunk_key = "\0".join((item["file_path"], item["symbol_name"], content))
    return CodeChunk(
        chunk_id=hashlib.sha256(chunk_key.encode()).hexdigest(),
        repository_id=repository_id,
        file_path=item["file_path"],
        language=item["language"],
        symbol_name=item["symbol_name"],
        start_line=int(item["start_line"]),
        end_line=int(item["end_line"]),
        content=content,
        content_hash=hashlib.sha256(content.encode()).hexdigest(),
        file_hash=file_hash,
        parser_status="evaluation_fixture",
    )


def _expected_rank(results: list[Any], expected: list[dict[str, str]]) -> int | None:
    for rank, result in enumerate(results, start=1):
        if any(
            result.file_path == target["file_path"]
            and result.symbol_name == target["symbol_name"]
            for target in expected
        ):
            return rank
    return None


def _aggregate(
    per_query: list[dict[str, Any]], method: str, elapsed: list[float]
) -> dict[str, Any]:
    ranks = [case["methods"][method]["expected_rank"] for case in per_query]
    reciprocal_ranks = [1.0 / rank if rank is not None else 0.0 for rank in ranks]
    hits_1 = sum(rank == 1 for rank in ranks)
    hits_3 = sum(rank is not None and rank <= 3 for rank in ranks)
    return {
        "hit_at_1": f"{hits_1}/{len(ranks)}",
        "hit_at_3": f"{hits_3}/{len(ranks)}",
        "mrr": round(statistics.mean(reciprocal_ranks), 4),
        "median_query_seconds": round(statistics.median(elapsed), 6),
    }


if __name__ == "__main__":
    raise SystemExit(main())
