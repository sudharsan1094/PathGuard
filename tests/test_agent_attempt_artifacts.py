from __future__ import annotations

import hashlib
import json

from agent.attempt_artifacts import AttemptArtifacts
from agent.attempt_artifacts import _git_head


def test_attempt_artifacts_preserve_patch_hash_and_repo_identity(tmp_path):
    repository = tmp_path / "repo"
    repository.mkdir()
    artifacts = AttemptArtifacts(repository, model="gemini/test", root=tmp_path / "outside")
    patch = "diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-old\n+new\n"
    record = artifacts.save_patch(patch, filename="candidate.patch", kind="candidate")
    artifacts.finish("verification_failed")

    assert artifacts.directory.is_relative_to(tmp_path / "outside")
    assert not artifacts.directory.is_relative_to(repository)
    assert (artifacts.directory / "candidate.patch").read_text(encoding="utf-8") == patch
    assert record["sha256"] == hashlib.sha256(patch.encode("utf-8")).hexdigest()
    manifest = json.loads((artifacts.directory / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["repository"]["identifier"] == str(repository.resolve())
    assert manifest["candidate"]["candidate"]["sha256"] == record["sha256"]
    assert manifest["final_status"] == "verification_failed"


def test_artifacts_redact_credentials_from_verification_output(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "sensitive-test-token")
    repository = tmp_path / "repo"
    repository.mkdir()
    artifacts = AttemptArtifacts(repository, model="gemini/test", root=tmp_path / "outside")
    artifacts.record_verification(
        policy={"ok": True, "violations": [], "touched_files": ["app.py"]},
        verification={"steps": {"repro": {"stdout_tail": "key=sensitive-test-token"}}},
        final_status="verified",
    )
    raw = (artifacts.directory / "manifest.json").read_text(encoding="utf-8")
    assert "sensitive-test-token" not in raw
    assert "[REDACTED]" in raw


def test_git_head_is_resolved_from_files_without_subprocess(tmp_path):
    repository = tmp_path / "repo"
    nested = repository / "target"
    git_dir = repository / ".git"
    nested.mkdir(parents=True)
    (git_dir / "refs" / "heads").mkdir(parents=True)
    (git_dir / "HEAD").write_text("ref: refs/heads/feature/rag-v1\n", encoding="ascii")
    expected = "1234567890abcdef1234567890abcdef12345678"
    (git_dir / "refs" / "heads" / "feature").mkdir(parents=True, exist_ok=True)
    (git_dir / "refs" / "heads" / "feature" / "rag-v1").write_text(
        expected + "\n", encoding="ascii"
    )

    assert _git_head(nested) == expected
