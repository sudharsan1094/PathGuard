from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    if value.casefold() in {"1", "true", "yes", "on"}:
        return True
    if value.casefold() in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be true or false.")


@dataclass(frozen=True)
class Settings:
    target_repos: Path = field(default_factory=lambda: Path(
        os.getenv("PATHGUARD_TARGET_REPOS") or PROJECT_ROOT / "target_repos").resolve())
    docker_image: str = field(default_factory=lambda: os.getenv(
        "PATHGUARD_DOCKER_IMAGE", "pathguard-runner"))
    memory_limit: str = "512m"
    cpu_limit: str = "1"
    pids_limit: int = 128
    default_timeout_s: int = 30
    max_timeout_s: int = 120
    pytest_timeout_s: int = 30
    max_output_bytes: int = 8_000
    max_file_bytes: int = 1_000_000
    max_tool_output_chars: int = 20_000
    max_search_results: int = 50
    max_search_files: int = 10_000
    # RAG indexing limits. Source text is never logged; these bound scan and chunk work.
    max_index_file_bytes: int = field(default_factory=lambda: int(
        os.getenv("PATHGUARD_RAG_MAX_FILE_BYTES", "1000000")))
    max_index_repository_bytes: int = field(default_factory=lambda: int(
        os.getenv("PATHGUARD_RAG_MAX_REPO_BYTES", "100000000")))
    max_index_files: int = field(default_factory=lambda: int(
        os.getenv("PATHGUARD_RAG_MAX_FILES", "20000")))
    max_chunk_bytes: int = field(default_factory=lambda: int(
        os.getenv("PATHGUARD_RAG_MAX_CHUNK_BYTES", "8000")))
    rag_index_dir: Path = field(default_factory=lambda: Path(
        os.getenv("PATHGUARD_RAG_INDEX_DIR", PROJECT_ROOT / ".pathguard" / "rag-index")
    ).expanduser().resolve())
    rag_embedding_model: str = field(default_factory=lambda: os.getenv(
        "PATHGUARD_RAG_EMBEDDING_MODEL", "nomic-ai/CodeRankEmbed"))
    rag_embedding_revision: str = field(default_factory=lambda: os.getenv(
        "PATHGUARD_RAG_EMBEDDING_REVISION",
        "3c4b60807d71f79b43f3c4363786d9493691f8b1"))
    rag_embedding_device: str = field(default_factory=lambda: os.getenv(
        "PATHGUARD_RAG_DEVICE", "cpu"))
    rag_embedding_batch_size: int = field(default_factory=lambda: int(
        os.getenv("PATHGUARD_RAG_EMBEDDING_BATCH_SIZE", "4")))
    rag_torch_threads: int = field(default_factory=lambda: int(
        os.getenv("PATHGUARD_RAG_TORCH_THREADS", "4")))
    rag_allow_keyword_only: bool = field(default_factory=lambda: _bool_env(
        "PATHGUARD_RAG_ALLOW_BM25_ONLY", False))
    rag_trust_remote_code: bool = field(default_factory=lambda: _bool_env(
        "PATHGUARD_RAG_TRUST_REMOTE_CODE", True))
    rag_model_local_files_only: bool = field(default_factory=lambda: _bool_env(
        "PATHGUARD_RAG_MODEL_LOCAL_FILES_ONLY", False))
    rag_retrieval_top_k: int = field(default_factory=lambda: int(
        os.getenv("PATHGUARD_RAG_TOP_K", "10")))
    rag_retrieval_candidate_k: int = field(default_factory=lambda: int(
        os.getenv("PATHGUARD_RAG_CANDIDATE_K", "40")))
    rag_rrf_constant: int = field(default_factory=lambda: int(
        os.getenv("PATHGUARD_RAG_RRF_CONSTANT", "60")))
    rag_max_query_chars: int = field(default_factory=lambda: int(
        os.getenv("PATHGUARD_RAG_MAX_QUERY_CHARS", "2048")))
    rag_context_token_budget: int = field(default_factory=lambda: int(
        os.getenv("PATHGUARD_RAG_CONTEXT_TOKEN_BUDGET", "6000")))
    rag_context_max_chunks: int = field(default_factory=lambda: int(
        os.getenv("PATHGUARD_RAG_CONTEXT_MAX_CHUNKS", "10")))
    rag_context_surrounding_lines: int = field(default_factory=lambda: int(
        os.getenv("PATHGUARD_RAG_CONTEXT_SURROUNDING_LINES", "2")))
    rag_max_bug_report_chars: int = field(default_factory=lambda: int(
        os.getenv("PATHGUARD_RAG_MAX_BUG_REPORT_CHARS", "20000")))
    max_workspace_bytes: int = 100_000_000
    max_workspace_files: int = 20_000
    max_synthesized_file_bytes: int = 100_000
    max_patch_bytes: int = 100_000
    max_patch_files: int = 10
    agent_backend: str = field(default_factory=lambda: os.getenv("PATHGUARD_AGENT_BACKEND", "groq"))
    agent_model: str = field(default_factory=lambda: os.getenv("PATHGUARD_AGENT_MODEL", ""))
    agent_docker_image: str = field(default_factory=lambda: os.getenv(
        "PATHGUARD_AGENT_DOCKER_IMAGE", "pathguard-runner"))
    agent_max_steps: int = field(default_factory=lambda: int(os.getenv("PATHGUARD_AGENT_MAX_STEPS", "12")))
    agent_timeout_s: int = field(default_factory=lambda: int(os.getenv("PATHGUARD_AGENT_TIMEOUT_S", "300")))
    agent_call_timeout_s: int = field(default_factory=lambda: int(os.getenv("PATHGUARD_AGENT_CALL_TIMEOUT_S", "60")))
    agent_cpu_limit: str = field(default_factory=lambda: os.getenv("PATHGUARD_AGENT_CPU_LIMIT", "1"))
    agent_memory_limit: str = field(default_factory=lambda: os.getenv("PATHGUARD_AGENT_MEMORY_LIMIT", "2g"))
    agent_pids_limit: int = field(default_factory=lambda: int(os.getenv("PATHGUARD_AGENT_PIDS_LIMIT", "128")))
    api_token: str = field(default_factory=lambda: os.getenv("PATHGUARD_API_TOKEN", ""))
    api_host: str = field(default_factory=lambda: os.getenv("PATHGUARD_API_HOST", "127.0.0.1"))
    api_port: int = field(default_factory=lambda: int(os.getenv("PATHGUARD_API_PORT", "8765")))
    api_allowed_origins: tuple[str, ...] = field(default_factory=lambda: tuple(
        item.strip() for item in os.getenv("PATHGUARD_API_ALLOWED_ORIGINS", "").split(",")
        if item.strip()))
    api_max_upload_bytes: int = field(default_factory=lambda: int(
        os.getenv("PATHGUARD_API_MAX_UPLOAD_BYTES", str(20 * 1024 * 1024))))
    snapshot_root: Path = field(default_factory=lambda: Path(os.getenv(
        "PATHGUARD_SNAPSHOT_ROOT", PROJECT_ROOT / ".pathguard" / "snapshots")).expanduser().resolve())
    artifact_root: Path = field(default_factory=lambda: Path(os.getenv(
        "PATHGUARD_ARTIFACT_ROOT", PROJECT_ROOT / ".pathguard" / "artifacts")).expanduser().resolve())
    api_queue_limit: int = field(default_factory=lambda: int(os.getenv("PATHGUARD_API_QUEUE_LIMIT", "32")))
    # Remote model access is disabled unless an administrator explicitly enables it.
    api_allow_remote_repair: bool = field(default_factory=lambda: _bool_env(
        "PATHGUARD_API_ALLOW_REMOTE_REPAIR", False))
    repair_max_calls: int = field(default_factory=lambda: int(os.getenv("PATHGUARD_REPAIR_MAX_CALLS", "3")))
    repair_max_input_tokens: int = field(default_factory=lambda: int(os.getenv("PATHGUARD_REPAIR_MAX_INPUT_TOKENS", "12000")))
    repair_max_output_tokens: int = field(default_factory=lambda: int(os.getenv("PATHGUARD_REPAIR_MAX_OUTPUT_TOKENS", "3000")))
    repair_total_token_budget: int = field(default_factory=lambda: int(os.getenv("PATHGUARD_REPAIR_TOTAL_TOKEN_BUDGET", "15000")))
    repair_timeout_s: int = field(default_factory=lambda: int(os.getenv("PATHGUARD_REPAIR_TIMEOUT_S", "90")))
    llm_provider: str = field(default_factory=lambda: os.getenv("PATHGUARD_LLM_PROVIDER", "groq").casefold())
    free_only: bool = field(default_factory=lambda: _bool_env("PATHGUARD_FREE_ONLY", True))
    planner_model: str = field(default_factory=lambda: os.getenv("PATHGUARD_TEST_PLANNER_MODEL", ""))
    patch_model: str = field(default_factory=lambda: os.getenv("PATHGUARD_PATCH_MODEL", ""))
    gemini_free_confirmed: bool = field(default_factory=lambda: _bool_env(
        "PATHGUARD_GEMINI_FREE_CONFIRMED", False))
    groq_model: str = field(default_factory=lambda: os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b"))
    groq_reasoning_effort: str = field(default_factory=lambda: os.getenv(
        "GROQ_REASONING_EFFORT", "low").casefold())
    groq_free_plan_confirmed: bool = field(default_factory=lambda: _bool_env(
        "GROQ_FREE_PLAN_CONFIRMED", False))
    groq_data_controls_confirmed: bool = field(default_factory=lambda: _bool_env(
        "GROQ_DATA_CONTROLS_CONFIRMED", False))
    groq_min_request_interval_s: float = field(default_factory=lambda: float(
        os.getenv("GROQ_MIN_REQUEST_INTERVAL_S", "6.1")))
    groq_max_retry_after_s: float = field(default_factory=lambda: float(
        os.getenv("GROQ_MAX_RETRY_AFTER_S", "15")))
    @property
    def allowed_roots(self) -> tuple[Path, ...]:
        # API snapshots have their own private root and are never supplied as caller paths.
        return (self.target_repos, self.snapshot_root)


def get_settings() -> Settings:
    from dotenv import load_dotenv

    load_dotenv()
    return Settings()
