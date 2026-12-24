"""MCP entry point that composes local RAG, the configured LLM, and PathGuard verification."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from agent.rag_workflow import BugReport, RAGBugFixWorkflow
from core.config import get_settings
from core.paths import validate_repo

mcp = FastMCP("pathguard-agent")


@mcp.tool()
def fix_bug_with_rag(
    repo_path: str,
    bug_description: str,
    repro_file: str,
    repro_source: str,
    error_messages: list[str] | None = None,
    stack_traces: list[str] | None = None,
    file_paths: list[str] | None = None,
    symbols: list[str] | None = None,
    technical_terms: list[str] | None = None,
    timeout_s: int | None = None,
) -> dict:
    """Propose and verify a patch; never apply it to the user's repository."""

    settings = get_settings()
    repo = validate_repo(repo_path, settings)
    if not repo.is_relative_to(settings.target_repos):
        raise ValueError("Repository must be inside target_repos.")
    report = BugReport(
        description=bug_description,
        error_messages=tuple(error_messages or ()),
        stack_traces=tuple(stack_traces or ()),
        file_paths=tuple(file_paths or ()),
        symbols=tuple(symbols or ()),
        technical_terms=tuple(technical_terms or ()),
    )
    return RAGBugFixWorkflow(settings=settings).run(
        repo,
        report,
        repro_file=repro_file,
        repro_source=repro_source,
        timeout_s=timeout_s,
    ).to_payload()


if __name__ == "__main__":
    # Load native RAG dependencies before FastMCP dispatches sync tools to worker threads.
    try:
        import chromadb  # noqa: F401
        import sentence_transformers  # noqa: F401
    except ImportError:
        # Keep startup available; the workflow reports missing optional RAG dependencies.
        pass

    mcp.run(transport="stdio")
