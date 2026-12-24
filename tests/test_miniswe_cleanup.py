from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from agent.miniswe_proposer import MiniSweProposalClient


def test_cleanup_removes_container_and_snapshot_once(monkeypatch, tmp_path):
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    environment = SimpleNamespace(container_id="container-1")
    docker_calls = []
    directory_calls = []

    def docker_run(args, **kwargs):
        docker_calls.append(args)
        return SimpleNamespace(returncode=0)

    def remove_directory(path):
        directory_calls.append(path)

    monkeypatch.setattr(subprocess, "run", docker_run)
    monkeypatch.setattr("agent.miniswe_proposer.shutil.rmtree", remove_directory)

    MiniSweProposalClient._cleanup(environment, snapshot)

    assert docker_calls == [["docker", "rm", "-f", "container-1"]]
    assert directory_calls == [snapshot]
    assert environment.container_id is None


def test_primary_lifecycle_error_wins_over_cleanup_error():
    primary = ValueError("agent failed first")
    cleanup = RuntimeError("cleanup failed later")
    with pytest.raises(ValueError, match="agent failed first") as raised:
        MiniSweProposalClient._raise_after_cleanup(primary, primary.__traceback__, cleanup)
    assert raised.value is primary
