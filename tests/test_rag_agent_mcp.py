from __future__ import annotations

import pytest

from core.config import Settings
from mcp_servers import agent_mcp


def test_rag_mcp_tool_routes_structured_report_to_workflow(tmp_path, monkeypatch):
    allowed = tmp_path / "repos"
    repo = allowed / "demo"
    repo.mkdir(parents=True)
    settings = Settings(target_repos=allowed)
    captured = {}

    class FakeWorkflow:
        def __init__(self, *, settings):
            captured["settings"] = settings

        def run(self, repo_path, report, **kwargs):
            captured["repo_path"] = repo_path
            captured["report"] = report
            captured["kwargs"] = kwargs

            class Result:
                def to_payload(self):
                    return {"status": "verified"}

            return Result()

    monkeypatch.setattr(agent_mcp, "get_settings", lambda: settings)
    monkeypatch.setattr(agent_mcp, "RAGBugFixWorkflow", FakeWorkflow)

    result = agent_mcp.fix_bug_with_rag(
        str(repo),
        "Unexpected status",
        "test_status.py",
        "def test_status(): pass\n",
        error_messages=["StatusError: 409"],
        stack_traces=["app.py:19"],
        file_paths=["src/status.py"],
        symbols=["get_status"],
        technical_terms=["conflict"],
        timeout_s=19,
    )

    assert result == {"status": "verified"}
    assert captured["settings"] is settings
    assert captured["repo_path"] == repo
    assert captured["report"].error_messages == ("StatusError: 409",)
    assert captured["report"].stack_traces == ("app.py:19",)
    assert captured["report"].file_paths == ("src/status.py",)
    assert captured["report"].symbols == ("get_status",)
    assert captured["report"].technical_terms == ("conflict",)
    assert captured["kwargs"] == {
        "repro_file": "test_status.py",
        "repro_source": "def test_status(): pass\n",
        "timeout_s": 19,
    }


def test_rag_mcp_tool_rejects_repository_outside_configured_root(tmp_path, monkeypatch):
    allowed = tmp_path / "repos"
    allowed.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.setattr(
        agent_mcp, "get_settings", lambda: Settings(target_repos=allowed),
    )

    with pytest.raises(ValueError):
        agent_mcp.fix_bug_with_rag(
            str(outside), "bug", "test_bug.py", "def test_bug(): pass\n",
        )
