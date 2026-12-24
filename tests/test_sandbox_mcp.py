import subprocess

import pytest

from mcp_servers.sandbox_mcp import (
    TARGET_REPOS,
    validate_repo_path,
    validate_test_file,
    run_docker,
)
from core.process import ProcessResult


def test_valid_repository_path():
    repo = validate_repo_path(str(TARGET_REPOS / "demo"))

    assert repo.is_dir()
    assert repo == (TARGET_REPOS / "demo").resolve()


def test_rejects_path_outside_target_repos():
    outside_path = TARGET_REPOS.parent / "README.md"

    with pytest.raises(ValueError):
        validate_repo_path(str(outside_path))


def test_rejects_nonexistent_repository():
    missing = TARGET_REPOS / "does_not_exist"

    with pytest.raises(ValueError):
        validate_repo_path(str(missing))


def test_run_docker_returns_structured_result(monkeypatch):
    evidence = (b"2 passed\nPATHGUARD_PYTEST_REPORT={\"schema\":1,\"exitstatus\":0,"
                b"\"collected_nodeids\":[\"test_x.py::test_one\",\"test_x.py::test_two\"],"
                b"\"collection_failures\":0,\"counts\":{\"passed\":2,\"failed\":0,"
                b"\"skipped\":0,\"xfailed\":0,\"xpassed\":0,\"deselected\":0,\"errors\":0},\"events\":[]}\n")
    expected = ProcessResult(returncode=0, stdout=evidence, stderr=b"")

    def fake_run(command, **kwargs):
        if command[1:3] == ["rm", "-f"]:
            return ProcessResult(returncode=1, stdout=b"", stderr=b"")
        assert "docker" in command[0]
        assert "--network" in command
        assert "none" in command
        assert "--memory" in command
        assert "--read-only" in command
        return expected

    monkeypatch.setattr("core.sandbox.run_bounded", fake_run)

    result = run_docker(
        str(TARGET_REPOS / "demo"),
        ["pytest", "-q"],
    )

    assert result["success"] is True
    assert result["exit_code"] == 0
    assert result["stdout"] == "2 passed"
    assert result["timed_out"] is False


def test_run_docker_reports_timeout(monkeypatch):
    def fake_run(command, **kwargs):
        if command[1:3] == ["rm", "-f"]:
            return ProcessResult(returncode=1, stdout=b"", stderr=b"")
        return ProcessResult(returncode=None, stdout=b"Running tests", stderr=b"", timed_out=True)

    monkeypatch.setattr("core.sandbox.run_bounded", fake_run)

    result = run_docker(
        str(TARGET_REPOS / "demo"),
        ["pytest", "-q"],
    )

    assert result["success"] is False
    assert result["timed_out"] is True
    assert result["status"] == "timeout"


def test_accepts_valid_test_file():
    repo = TARGET_REPOS / "demo"

    result = validate_test_file(repo, "test_math.py")

    assert result == "test_math.py"


def test_rejects_path_traversal():
    repo = TARGET_REPOS / "demo"

    with pytest.raises(ValueError):
        validate_test_file(repo, "../../README.md")


def test_rejects_absolute_test_path():
    repo = TARGET_REPOS / "demo"

    with pytest.raises(ValueError):
        validate_test_file(repo, str((repo / "test_math.py").resolve()))


def test_rejects_missing_test_file():
    repo = TARGET_REPOS / "demo"

    with pytest.raises(ValueError):
        validate_test_file(repo, "missing_test.py")


def test_rejects_non_python_file():
    repo = TARGET_REPOS / "demo"

    with pytest.raises(ValueError):
        validate_test_file(repo, "README.md")
