from __future__ import annotations

import json

import pytest

from api.models import JobRequest
from api.service import _render_call, _test_name, execute_job
from api.service import persist_artifacts
from core.config import Settings


def test_demo_python_call_generates_assertion_without_eval():
    request = JobRequest.model_validate({
        "snapshot_id": "snap_" + "a" * 32, "mode": "verify", "candidate_patch": "diff --git...",
        "reproduction": {"kind": "python_call", "module": "task", "function": "update_task",
                         "args": [{"title": "Learn Java", "status": "open"}, {"status": "done"}],
                         "expected": {"title": "Learn Java", "status": "done"}},
    })
    name, source = _render_call(request.reproduction)
    assert name == "test_pathguard_repro.py"
    assert "importlib.import_module('task')" in source
    assert "assert actual == _case['expected']" in source
    assert "eval(" not in source
    assert json.loads(source.split("json.loads(", 1)[1].split(")", 1)[0].strip("'\""))


@pytest.mark.parametrize("module,function", [("../task", "run"), ("task", "update-task"), ("task;os", "run")])
def test_python_call_rejects_invalid_identifiers(tmp_path, module, function):
    from api.models import PythonCall
    with pytest.raises(ValueError):
        _render_call(PythonCall(kind="python_call", module=module, function=function, expected=None))


@pytest.mark.parametrize("value", ["../test_bad.py", "C:/test_bad.py", "src/app.py", "tests/test_ok.py"])
def test_reproduction_filename_validation(value):
    if value == "tests/test_ok.py":
        assert _test_name(value) == value
    else:
        with pytest.raises(ValueError):
            _test_name(value)


def test_job_model_rejects_contradictory_repair_or_verify_fields():
    with pytest.raises(ValueError):
        JobRequest.model_validate({"snapshot_id": "snap_" + "b" * 32, "mode": "verify"})
    with pytest.raises(ValueError):
        JobRequest.model_validate({"snapshot_id": "snap_" + "b" * 32, "mode": "repair",
                                   "proposer": "none", "reproduction": {"kind": "existing_node", "node_id": "tests/test_x.py::test_x"}})
    default_provider = JobRequest.model_validate({"snapshot_id": "snap_" + "b" * 32,
        "mode": "repair", "proposer": "llm", "allow_remote": True,
        "reproduction": {"kind": "existing_node", "node_id": "tests/test_x.py::test_x"}})
    assert default_provider.provider is None
    request = JobRequest.model_validate({"snapshot_id": "snap_" + "b" * 32, "mode": "repair",
                                        "proposer": "llm", "provider": "groq",
                                        "allow_remote": True,
                                        "reproduction": {"kind": "existing_node", "node_id": "tests/test_x.py::test_x"}})
    assert request.proposer == "llm" and request.provider == "groq"


def test_free_only_mode_blocks_unconfirmed_gemini_before_call(tmp_path):
    request = JobRequest.model_validate({
        "snapshot_id": "snap_" + "a" * 32, "mode": "repair", "proposer": "llm",
        "allow_remote": True, "bug_description": "a failure",
        "reproduction": {"kind": "test_source", "filename": "test_x.py",
                         "source": "def test_x(): assert False\n"},
    })
    settings = Settings(target_repos=tmp_path, api_allow_remote_repair=True,
                        llm_provider="gemini", free_only=True, gemini_free_confirmed=False)
    result = execute_job(request, {"path": tmp_path}, settings)
    assert result["verdict"] == "provider_unavailable"
    assert "GEMINI_FREE_CONFIRMED" in result["reason"]


@pytest.mark.parametrize("free_confirmed,data_confirmed,expected", [
    (False, True, "free-plan"), (True, False, "data controls"),
])
def test_groq_repair_requires_free_account_and_data_controls_before_provider_setup(
    tmp_path, free_confirmed, data_confirmed, expected,
):
    request = JobRequest.model_validate({
        "snapshot_id": "snap_" + "a" * 32, "mode": "repair", "proposer": "llm",
        "provider": "groq",
        "allow_remote": True, "bug_description": "synthetic issue",
        "reproduction": {"kind": "test_source", "filename": "test_x.py",
                         "source": "def test_x(): assert False\\n"},
    })
    settings = Settings(target_repos=tmp_path, api_allow_remote_repair=True,
                        groq_free_plan_confirmed=free_confirmed,
                        groq_data_controls_confirmed=data_confirmed)
    result = execute_job(request, {"path": tmp_path}, settings)
    assert result["verdict"] == "provider_unavailable"
    assert expected in result["reason"]


def test_mini_agent_cannot_bypass_gemini_free_use_confirmation(tmp_path):
    request = JobRequest.model_validate({
        "snapshot_id": "snap_" + "a" * 32, "mode": "repair", "proposer": "mini-agent",
        "allow_remote": True, "bug_description": "synthetic issue",
        "reproduction": {"kind": "test_source", "filename": "test_x.py",
                         "source": "def test_x(): assert False\\n"},
    })
    settings = Settings(target_repos=tmp_path, api_allow_remote_repair=True,
                        llm_provider="groq", free_only=True, gemini_free_confirmed=False)
    result = execute_job(request, {"path": tmp_path}, settings)
    assert result["verdict"] == "provider_unavailable"
    assert "GEMINI_FREE_CONFIRMED" in result["reason"]


def test_remote_repair_requires_both_administrator_and_job_opt_in(tmp_path):
    request = JobRequest.model_validate({
        "snapshot_id": "snap_" + "c" * 32, "mode": "repair", "proposer": "groq",
        "allow_remote": True, "bug_description": "status update drops fields",
        "reproduction": {"kind": "python_call", "module": "task", "function": "update_task",
                         "expected": {"title": "preserved"}},
    })
    settings = Settings(target_repos=tmp_path, api_allow_remote_repair=False)
    result = execute_job(request, {"path": tmp_path}, settings)
    assert result["verdict"] == "remote_repair_disabled"
    assert "API_KEY" not in str(result)


def test_generated_candidate_diff_is_persisted_exactly(tmp_path):
    patch = "diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-a\n+b\n"
    settings = Settings(artifact_root=tmp_path / "artifacts")
    request = JobRequest.model_validate({"snapshot_id": "snap_" + "d" * 32,
                                         "mode": "repair", "proposer": "gemini",
                                         "allow_remote": True,
                                         "bug_description": "bug",
                                         "reproduction": {"kind": "test_source", "filename": "test_bug.py",
                                                          "source": "def test_bug(): assert False\n"}})
    result = {"verdict": "regression_failed", "verified": False, "candidate_patch": patch}
    artifacts = persist_artifacts(settings, "job_test", request.snapshot_id, request, result,
                                  {"digest": "sha", "commit": "abc", "source": {"kind": "github"}})
    saved = (settings.artifact_root / request.snapshot_id / "job_test" / "candidate.patch").read_text()
    assert saved == patch
    assert artifacts["candidate_patch"]["sha256"] == result["candidate_sha256"]
