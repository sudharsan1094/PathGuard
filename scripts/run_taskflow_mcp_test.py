import asyncio
import json
import hashlib
import os
import re
import time
from datetime import timedelta
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"

arguments = {
    "repo_path": str(
        ROOT / "target_repos" / "TaskFlow" / "TaskFlow"
    ),
    "bug_description": (
        "When updating a task using PATCH with only the status field, "
        "the API incorrectly overwrites the existing title with "
        "'Untitled task' and the description with null. A partial update "
        "must modify only explicitly supplied fields. Unspecified fields "
        "must retain their existing values."
    ),
    "repro_file": "tests/test_update_status_repro.py",
    "repro_source": '''
def test_status_only_update_preserves_existing_fields(
    client, create_task
):
    task = create_task()

    response = client.patch(
        f"/tasks/{task["id"]}",
        json={"status": "completed"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["title"] == "Learn Java"
    assert body["description"] == "Study collections"
''',
    "error_messages": [
        "AssertionError: assert 'Untitled task' == 'Learn Java'"
    ],
    "file_paths": ["app/services/task_service.py"],
    "symbols": ["update_task"],
    "technical_terms": [
        "PATCH",
        "partial update",
        "exclude_unset",
        "SQLAlchemy",
    ],
    "timeout_s": 120,
}


def _payload_from_result(result):
    payload = getattr(result, "structuredContent", None)
    if isinstance(payload, dict):
        return payload
    for item in result.content:
        text = getattr(item, "text", None)
        if not text:
            continue
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            return payload
    return None


def _patch_structure(patch):
    """Report unified-diff structure without logging any repository text."""
    lines = patch.splitlines()
    summaries = []
    hunk = None
    for number, line in enumerate(lines, 1):
        match = re.match(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
        if match:
            if hunk is not None:
                summaries.append(hunk)
            hunk = {
                "line": number,
                "declared_old": int(match.group(2) or 1),
                "declared_new": int(match.group(4) or 1),
                "actual_old": 0,
                "actual_new": 0,
                "malformed_lines": 0,
            }
        elif hunk is not None:
            if line.startswith("\\"):
                continue
            if line.startswith("-"):
                hunk["actual_old"] += 1
            elif line.startswith("+"):
                hunk["actual_new"] += 1
            elif line.startswith(" "):
                hunk["actual_old"] += 1
                hunk["actual_new"] += 1
            elif line.startswith(("diff --git ", "@@ ")):
                summaries.append(hunk)
                hunk = None
            else:
                hunk["malformed_lines"] += 1
    if hunk is not None:
        summaries.append(hunk)
    return {
        "line_count": len(lines),
        "has_diff_git_header": any(line.startswith("diff --git ") for line in lines),
        "hunk_count": len(summaries),
        "hunks": summaries,
    }


def _print_safe_result(result):
    """Print workflow evidence without source text, test output, or credentials."""
    print("tool_reported_error:", result.isError)
    payload = _payload_from_result(result)
    if payload is None:
        print("workflow_payload_available: no")
        return

    print("workflow_status:", payload.get("status", "unknown"))
    print("workflow_message:", payload.get("message", ""))
    context = payload.get("retrieved_context") or {}
    chunks = context.get("chunks", []) if isinstance(context, dict) else []
    print("retrieved_context_count:", len(chunks))
    for chunk in chunks:
        print("retrieved_chunk:", json.dumps({
            key: chunk.get(key)
            for key in (
                "file_path", "symbol_name", "start_line", "end_line",
                "reciprocal_rank_score", "semantic_score", "keyword_score",
            )
        }, ensure_ascii=True))

    proposal = payload.get("proposal") or {}
    patch = proposal.get("patch", "") if isinstance(proposal, dict) else ""
    files = sorted(set(re.findall(r"^\+\+\+ b/(.+)$", patch, re.MULTILINE)))
    print("candidate_patch_received:", bool(patch.strip()))
    if patch:
        print("candidate_patch_sha256:", hashlib.sha256(patch.encode("utf-8")).hexdigest())
        print("candidate_patch_files:", ",".join(files))

    verification = payload.get("verification") or {}
    if isinstance(verification, dict):
        print("verification_flags:", json.dumps({
            key: verification.get(key)
            for key in (
                "policy_ok", "reproduced_before", "repro_passes_after",
                "regression_green", "verified",
            )
        }, ensure_ascii=True))
        for name, step in (verification.get("steps") or {}).items():
            if isinstance(step, dict):
                print("verification_step:", json.dumps({
                    "name": name,
                    "status": step.get("status"),
                    "exit_code": step.get("exit_code"),
                    "duration_ms": step.get("duration_ms"),
                    "summary": step.get("summary"),
                }, ensure_ascii=True))
                if step.get("status") == "patch_rejected" and step.get("detail"):
                    print("patch_rejection_detail:", step["detail"])
                    if patch:
                        print("candidate_patch_structure:", json.dumps(
                            _patch_structure(patch), ensure_ascii=True
                        ))

async def main():
    if not PYTHON.exists():
        raise FileNotFoundError(f"PathGuard Python not found: {PYTHON}")

    server = StdioServerParameters(
        command=str(PYTHON),
        args=["-m", "mcp_servers.agent_mcp"],
        cwd=str(ROOT),
        env=os.environ.copy(),
    )

    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            initialization_started = time.perf_counter()
            await session.initialize()
            print("MCP initialization seconds:", round(time.perf_counter() - initialization_started, 3))

            tools = await session.list_tools()
            print("Available MCP tools:")
            for tool in tools.tools:
                print(f"- {tool.name}")

            print("\nInvoking fix_bug_with_rag...")
            result = await asyncio.wait_for(
                session.call_tool(
                    "fix_bug_with_rag",
                    arguments=arguments,
                    read_timeout_seconds=timedelta(seconds=660),
                ),
                timeout=660,
            )

            print("\nSafe MCP result summary:")
            _print_safe_result(result)

if __name__ == "__main__":
    os.chdir(ROOT)
    try:
        asyncio.run(main())
    except TimeoutError:
        print("MCP invocation timed out; workflow success was not established.")
        raise SystemExit(2)
