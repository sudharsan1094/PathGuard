from __future__ import annotations

import hashlib
import json
import os
import re
import time
import threading
from pathlib import Path, PurePosixPath

from api.models import (ExistingNode, JobRequest, MappingUpdateProperty, PythonCall,
                        SchemathesisOperation, SortedListProperty, TestSource)
from core.config import Settings
from core.sandbox import DockerSandbox
from core.verify import verify_patch


def _test_name(name: str) -> str:
    rel = PurePosixPath(name.replace("\\", "/"))
    if ":" in name or rel.is_absolute() or ".." in rel.parts or not (rel.name.startswith("test_") or rel.name.endswith("_test.py")) or rel.suffix != ".py":
        raise ValueError("reproduction filename must be a relative pytest test-file path")
    return rel.as_posix()


def _render_call(repro: PythonCall) -> tuple[str, str]:
    if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", repro.module):
        raise ValueError("module must be a dotted Python identifier")
    if not re.fullmatch(r"[A-Za-z_]\w*", repro.function):
        raise ValueError("function must be a Python identifier")
    values = json.dumps({"args": repro.args, "kwargs": repro.kwargs, "expected": repro.expected},
                        ensure_ascii=False, separators=(",", ":"))
    source = (
        "import importlib, json\n"
        f"_case = json.loads({values!r})\n"
        f"_target = importlib.import_module({repro.module!r})\n"
        f"def test_pathguard_expected_behavior():\n"
        f"    actual = getattr(_target, {repro.function!r})(*_case['args'], **_case['kwargs'])\n"
        f"    assert actual == _case['expected']\n"
    )
    return "test_pathguard_repro.py", source


def _failure_kind(result) -> str:
    structured = result.pytest_report or {}
    failed = [event.get("failure_category") for event in structured.get("events", [])
              if event.get("outcome") == "failed"]
    if failed:
        return str(failed[0])
    text = result.stdout_tail + "\n" + result.stderr_tail
    if "AssertionError" in text or "assert " in text:
        return "assertion"
    if "ImportError" in text or "ModuleNotFoundError" in text:
        return "import"
    if "ERROR collecting" in text or "CollectionError" in text:
        return "collection"
    return "runner"


def _counts_clean(result, *, require_pass: bool) -> bool:
    counts = result.summary
    evidence = result.pytest_report
    if (result.truncated or not counts or evidence is None or evidence.get("schema") != 1
            or evidence.get("exitstatus") != result.exit_code
            or counts.get("errors", 0) or counts.get("xfailed", 0) or counts.get("xpassed", 0)):
        return False
    if counts.get("skipped", 0) or counts.get("deselected", 0):
        return False
    if require_pass:
        return result.status == "passed" and counts.get("passed", 0) > 0 and counts.get("failed", 0) == 0
    return result.status == "failed" and counts.get("failed", 0) > 0


def _contains_node(result, node_id: str) -> bool:
    evidence = result.pytest_report or {}
    nodeids = evidence.get("collected_nodeids", [])
    if "::" in node_id:
        return node_id in nodeids
    return any(value == node_id or value.startswith(node_id + "::") for value in nodeids)


def execute_job(request: JobRequest, snapshot: dict, settings: Settings,
                cancel_event: threading.Event | None = None) -> dict:
    """Run a deterministic job using only the independent Docker verifier."""
    started = time.perf_counter()
    sandbox = DockerSandbox(settings, cancel_event=cancel_event)
    def cancelled(*results) -> bool:
        return (cancel_event is not None and cancel_event.is_set()) or any(
            result.status == "cancelled" for result in results)
    repo = snapshot["path"]
    repro_name = None
    repro_source = None
    targets: list[str] | None = None
    files = {}
    generated_test = None
    if isinstance(request.reproduction, PythonCall):
        repro_name, repro_source = _render_call(request.reproduction)
        files[repro_name] = repro_source
        targets = [repro_name]
    elif isinstance(request.reproduction, TestSource):
        repro_name = _test_name(request.reproduction.filename)
        repro_source = request.reproduction.source
        files[repro_name] = repro_source
        targets = [repro_name]
    elif isinstance(request.reproduction, (MappingUpdateProperty, SortedListProperty,
                                           SchemathesisOperation)):
        from api.test_generation import generate_test
        generated = generate_test(request.reproduction)
        generated_test = {"provenance": generated.provenance, "examples": generated.examples,
                          "filename": generated.filename, "plan": generated.plan}
        repro_name, repro_source = generated.filename, generated.source
        files[repro_name] = repro_source
        targets = [repro_name]
    elif isinstance(request.reproduction, ExistingNode):
        node_id = request.reproduction.node_id
        if node_id.startswith("-") or ".." in PurePosixPath(node_id.split("::", 1)[0]).parts:
            raise ValueError("existing node ID is not a safe relative test reference")
        rel = _test_name(node_id.split("::", 1)[0])
        selectors = node_id.split("::")[1:]
        if any(not re.fullmatch(r"[A-Za-z_]\w*(?:\[[^\]\r\n/\\]{0,100}\])?", part)
               for part in selectors):
            raise ValueError("existing node ID is malformed")
        targets = [node_id]

    if request.mode == "test":
        result = sandbox.run_pytest(repo, targets, files=files)
        if result.status == "cancelled":
            return {"verdict": "cancelled", "verified": False, "reason": result.detail,
                    "result": result.model_dump()}
        passed = _counts_clean(result, require_pass=True)
        result_payload = {"verdict": "tests_passed" if passed else "tests_failed",
                "verified": False, "policy_ok": None, "reproduced_before": None,
                "repro_passes_after": None, "regression_green": passed,
                "result": result.model_dump(), "elapsed_ms": int((time.perf_counter()-started)*1000)}
        if generated_test is not None:
            result_payload["generated_test"] = generated_test
        return result_payload

    if request.mode == "repair":
        if not settings.api_allow_remote_repair or not request.allow_remote:
            return {"verdict": "remote_repair_disabled", "verified": False,
                    "reason": "Remote repair requires administrator and per-job opt-in."}
        if cancel_event is not None and cancel_event.is_set():
            return {"verdict": "cancelled", "verified": False, "reason": "Job was cancelled before proposal."}
        from dataclasses import replace
        from agent.rag_workflow import BugReport, RAGBugFixWorkflow
        provider_name = request.provider or (
            settings.llm_provider if request.proposer == "llm" else request.proposer
        )
        if (provider_name == "gemini" and settings.free_only
                and not settings.gemini_free_confirmed):
            return {"verdict": "provider_unavailable", "verified": False,
                    "reason": "Free-only mode requires PATHGUARD_GEMINI_FREE_CONFIRMED=true before Gemini use."}
        if (provider_name == "mini-agent" and settings.free_only
                and not settings.gemini_free_confirmed):
            return {"verdict": "provider_unavailable", "verified": False,
                    "reason": "Free-only mode requires PATHGUARD_GEMINI_FREE_CONFIRMED=true before mini-swe Gemini use."}
        if provider_name == "groq" and not settings.groq_free_plan_confirmed:
            return {"verdict": "provider_unavailable", "verified": False,
                    "reason": "Confirm the Groq free-plan account before enabling inference."}
        if provider_name == "groq" and not settings.groq_data_controls_confirmed:
            return {"verdict": "provider_unavailable", "verified": False,
                    "reason": "Confirm Groq data controls before sending repository context."}
        if isinstance(request.reproduction, PythonCall):
            repro_name, repro_source = _render_call(request.reproduction)
            strict_repro = TestSource(kind="test_source", filename=repro_name, source=repro_source)
        elif isinstance(request.reproduction, TestSource):
            repro_name, repro_source = _test_name(request.reproduction.filename), request.reproduction.source
            strict_repro = request.reproduction
        elif isinstance(request.reproduction, (MappingUpdateProperty, SortedListProperty,
                                               SchemathesisOperation)):
            from api.test_generation import generate_test
            generated = generate_test(request.reproduction)
            generated_test = {"provenance": generated.provenance, "examples": generated.examples,
                              "filename": generated.filename, "plan": generated.plan}
            repro_name, repro_source = generated.filename, generated.source
            strict_repro = TestSource(kind="test_source", filename=repro_name,
                                      source=repro_source)
        else:
            node_id = request.reproduction.node_id
            repro_name = _test_name(node_id.split("::", 1)[0])
            try:
                repro_source = (Path(repo) / repro_name).read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                return {"verdict": "invalid_reproduction", "verified": False,
                        "reason": "Existing reproduction source could not be read safely."}
            strict_repro = request.reproduction
        llm = None
        try:
            max_input_tokens, max_output_tokens = _repair_token_caps(settings)
            if provider_name == "gemini":
                from agent.llm import GeminiClient
                llm = GeminiClient(model=settings.patch_model or settings.agent_model or None,
                                   # One request per direct proposal keeps total-job accounting exact.
                                   max_retries=0,
                                   max_output_tokens=max_output_tokens,
                                   max_input_tokens=max_input_tokens,
                                   timeout_s=settings.repair_timeout_s)
            elif provider_name == "groq":
                from agent.groq_client import GroqClient
                llm = GroqClient(
                    settings.groq_model, max_input_tokens=max_input_tokens,
                    max_output_tokens=max_output_tokens,
                    max_total_tokens=settings.repair_total_token_budget,
                    max_calls=settings.repair_max_calls,
                    timeout_s=settings.repair_timeout_s,
                    reasoning_effort=settings.groq_reasoning_effort,
                    min_request_interval_s=settings.groq_min_request_interval_s,
                    max_retry_after_s=settings.groq_max_retry_after_s,
                    free_plan_confirmed=settings.groq_free_plan_confirmed,
                    data_controls_confirmed=settings.groq_data_controls_confirmed)
            elif provider_name == "mini-agent":
                from agent.miniswe_proposer import MiniSweProposalClient
                llm = MiniSweProposalClient(settings=replace(
                    settings, agent_backend="mini-swe-agent",
                    agent_model=settings.agent_model or settings.patch_model))
            else:
                return {"verdict": "provider_unavailable", "verified": False,
                        "reason": "The requested proposal provider is unavailable."}
        except (ImportError, OSError, RuntimeError, ValueError) as error:
            return {"verdict": "provider_unavailable", "verified": False,
                    "reason": f"Provider setup failed ({type(error).__name__})."}
        provider_settings = replace(settings, agent_backend="gemini" if provider_name == "gemini" else
                                     "mini-swe-agent" if provider_name == "mini-agent" else provider_name)
        report = BugReport(description=request.bug_description,
                           file_paths=(repro_name,),
                           technical_terms=("reproduction test", "regression verification"))
        workflow = RAGBugFixWorkflow(llm=llm, settings=provider_settings)
        proposal_result = workflow.run(repo, report, repro_file=repro_name,
                                       repro_source=repro_source, verify_candidate=False)
        if proposal_result.status != "candidate_ready" or proposal_result.proposal is None:
            return {"verdict": proposal_result.status, "verified": False,
                    "reason": proposal_result.message,
                    "retrieval_mode": proposal_result.retrieval_mode,
                    "model_calls": len(getattr(llm, "calls", [])),
                    "model_usage": _model_usage(llm, provider_name, settings.repair_total_token_budget)}
        if cancel_event is not None and cancel_event.is_set():
            return {"verdict": "cancelled", "verified": False,
                    "reason": "Job was cancelled after proposal and before verification.",
                    "candidate_patch": proposal_result.proposal.patch,
                    "model_usage": _model_usage(llm, provider_name, settings.repair_total_token_budget)}
        verify_request = JobRequest(snapshot_id=request.snapshot_id, mode="verify", runner=request.runner,
                                    reproduction=strict_repro,
                                    candidate_patch=proposal_result.proposal.patch)
        verified = execute_job(verify_request, snapshot, settings, cancel_event)
        verified.update({"proposal_summary": proposal_result.proposal.summary,
                         "retrieval_mode": proposal_result.retrieval_mode,
                         "model_calls": len(getattr(llm, "calls", [])),
                         "model_provider": provider_name,
                         "model_usage": _model_usage(llm, provider_name,
                                                     settings.repair_total_token_budget),
                         "candidate_patch": proposal_result.proposal.patch})
        if generated_test is not None:
            verified["generated_test"] = generated_test
        return verified

    patch = request.candidate_patch or ""
    if cancel_event is not None and cancel_event.is_set():
        return {"verdict": "cancelled", "verified": False, "reason": "Job was cancelled before verification."}
    if isinstance(request.reproduction, ExistingNode):
        from core.policy import check_patch
        policy = check_patch(patch, settings)
        if not policy.ok:
            return {"verdict": "policy_rejected", "verified": False, "policy_ok": False,
                    "policy": policy.__dict__}
        baseline1 = sandbox.run_pytest(repo, targets)
        baseline2 = sandbox.run_pytest(repo, targets)
        if cancelled(baseline1, baseline2):
            return {"verdict": "cancelled", "verified": False, "reason": "Job was cancelled during reproduction."}
        if not (_contains_node(baseline1, targets[0]) and _contains_node(baseline2, targets[0])
                and _counts_clean(baseline1, require_pass=False) and _counts_clean(baseline2, require_pass=False)
                and _failure_kind(baseline1) == "assertion" and _failure_kind(baseline2) == "assertion"):
            return {"verdict": "unstable_repro", "verified": False, "policy_ok": True,
                    "baseline": [baseline1.model_dump(), baseline2.model_dump()]}
        after = sandbox.run_pytest(repo, targets, patch=patch)
        if cancelled(after):
            return {"verdict": "cancelled", "verified": False, "reason": "Job was cancelled during candidate verification."}
        if not (_contains_node(after, targets[0]) and _counts_clean(after, require_pass=True)):
            return {"verdict": "repro_failed_after", "verified": False, "policy_ok": True,
                    "reproduced_before": True, "repro_passes_after": False,
                    "reproduction": after.model_dump()}
        base_suite = sandbox.run_pytest(repo)
        if cancelled(base_suite):
            return {"verdict": "cancelled", "verified": False, "reason": "Job was cancelled during baseline regression."}
        patched_suite = sandbox.run_pytest(repo, patch=patch)
        if cancelled(patched_suite):
            return {"verdict": "cancelled", "verified": False, "reason": "Job was cancelled during patched regression."}
        green = (_counts_clean(base_suite, require_pass=True)
                 and _counts_clean(patched_suite, require_pass=True)
                 and patched_suite.summary.get("passed", 0) >= base_suite.summary.get("passed", 0)
                 and patched_suite.summary.get("failed", 0) <= base_suite.summary.get("failed", 0))
        return {"verdict": "verified" if green else "regression_failed",
                "verified": green, "policy_ok": True, "reproduced_before": True,
                "repro_passes_after": True, "regression_green": green,
                "baseline": [baseline1.model_dump(), baseline2.model_dump()],
                "reproduction": after.model_dump(), "regression_before": base_suite.model_dump(),
                "regression_after": patched_suite.model_dump(),
                "elapsed_ms": int((time.perf_counter()-started)*1000)}

    from core.policy import check_patch
    policy = check_patch(patch, settings)
    if not policy.ok:
        return {"verdict": "policy_rejected", "verified": False, "policy_ok": False,
                "policy": {"violations": policy.violations, "touched_files": policy.touched_files}}

    # A new or supplied reproduction is frozen and must fail twice on separate clean copies.
    baseline_repro = [sandbox.run_pytest(repo, targets, files=files) for _ in range(2)]
    if cancelled(*baseline_repro):
        return {"verdict": "cancelled", "verified": False, "reason": "Job was cancelled during reproduction."}
    expected_node = targets[0] if targets else ""
    if not all(_contains_node(item, expected_node) and _counts_clean(item, require_pass=False)
               and _failure_kind(item) == "assertion"
               for item in baseline_repro):
        return {"verdict": "unstable_repro", "verified": False, "policy_ok": True,
                "baseline_reproduction": [item.model_dump() for item in baseline_repro],
                "elapsed_ms": int((time.perf_counter()-started)*1000)}
    base_suite = sandbox.run_pytest(repo)
    if cancelled(base_suite):
        return {"verdict": "cancelled", "verified": False, "reason": "Job was cancelled during baseline regression."}
    if not _counts_clean(base_suite, require_pass=True):
        return {"verdict": "insufficient_regression", "verified": False, "policy_ok": True,
                "reproduced_before": True, "regression_before": base_suite.model_dump(),
                "reason": "The original regression suite is not clean or has no collected tests."}
    after = sandbox.run_pytest(repo, targets, files=files, patch=patch)
    if cancelled(after):
        return {"verdict": "cancelled", "verified": False, "reason": "Job was cancelled during candidate verification."}
    if not (_contains_node(after, expected_node) and _counts_clean(after, require_pass=True)):
        return {"verdict": "repro_failed_after", "verified": False, "policy_ok": True,
                "reproduced_before": True, "repro_passes_after": False,
                "reproduction_after": after.model_dump()}
    patched_suite = sandbox.run_pytest(repo, files=files, patch=patch)
    if cancelled(patched_suite):
        return {"verdict": "cancelled", "verified": False, "reason": "Job was cancelled during patched regression."}
    expected_count = base_suite.summary.get("passed", 0) + (1 if files else 0)
    before_nodes = set((base_suite.pytest_report or {}).get("collected_nodeids", []))
    after_nodes = set((patched_suite.pytest_report or {}).get("collected_nodeids", []))
    if files:
        after_original_nodes = {node for node in after_nodes
                                if node != expected_node and not node.startswith(expected_node + "::")}
    else:
        after_original_nodes = after_nodes
    node_sets_match = after_original_nodes == before_nodes
    green = (_counts_clean(patched_suite, require_pass=True)
             and patched_suite.summary.get("passed", 0) == expected_count and node_sets_match)
    return {"verdict": "verified" if green else "regression_failed", "verified": green,
            "policy_ok": True, "policy": {"violations": [], "touched_files": policy.touched_files},
            "reproduced_before": True, "repro_passes_after": True, "regression_green": green,
            "baseline_reproduction": [item.model_dump() for item in baseline_repro],
            "regression_before": base_suite.model_dump(), "reproduction_after": after.model_dump(),
            "regression_after": patched_suite.model_dump(),
            "elapsed_ms": int((time.perf_counter()-started)*1000)}


def _repair_token_caps(settings: Settings) -> tuple[int, int]:
    if settings.repair_total_token_budget < 2:
        raise ValueError("PATHGUARD_REPAIR_TOTAL_TOKEN_BUDGET must be at least 2.")
    output = min(settings.repair_max_output_tokens, settings.repair_total_token_budget - 1)
    input_tokens = min(settings.repair_max_input_tokens,
                       settings.repair_total_token_budget - output)
    output = min(output, settings.repair_total_token_budget - input_tokens)
    if input_tokens < 1 or output < 1:
        raise ValueError("Repair input and output token limits must be positive.")
    return input_tokens, output


def _model_usage(client, provider: str, token_budget: int) -> dict:
    records = [record for record in getattr(client, "calls", [])
               if hasattr(record, "latency_ms")]
    request_count = sum(max(1, int(getattr(record, "attempts", 1))) for record in records)
    prompt_actual = [record.prompt_tokens for record in records
                     if getattr(record, "prompt_tokens", None) is not None]
    completion_actual = [record.completion_tokens for record in records
                         if getattr(record, "completion_tokens", None) is not None]
    prompt_estimates = [record.estimated_prompt_tokens for record in records
                        if getattr(record, "estimated_prompt_tokens", None) is not None]
    costs = [record.cost_usd for record in records if getattr(record, "cost_usd", None) is not None]
    return {
        "provider": provider,
        "model": getattr(client, "model", None),
        "requests": request_count,
        "successful_responses": sum(bool(getattr(record, "success", True)) for record in records),
        "actual_prompt_tokens": sum(prompt_actual) if prompt_actual else None,
        "actual_completion_tokens": sum(completion_actual) if completion_actual else None,
        "estimated_prompt_tokens": sum(prompt_estimates) if prompt_estimates else None,
        "latency_ms": sum(int(record.latency_ms) for record in records),
        "reported_cost_usd": sum(float(cost) for cost in costs) if costs else None,
        "cost_reporting_complete": bool(records) and len(costs) == len(records),
        "error_categories": [record.error_category for record in records
                             if getattr(record, "error_category", None)],
        "finish_reasons": [record.finish_reason for record in records
                           if getattr(record, "finish_reason", None)],
        "reasoning_tokens": sum(record.reasoning_tokens for record in records
                                if getattr(record, "reasoning_tokens", None) is not None) or None,
        "total_token_budget": token_budget,
    }


def persist_artifacts(settings: Settings, job_id: str, snapshot_id: str, request: JobRequest,
                      result: dict, snapshot: dict | None = None) -> dict:
    root = settings.artifact_root / snapshot_id / job_id
    root.mkdir(parents=True, exist_ok=False)
    created = {}
    candidate_patch = request.candidate_patch or result.get("candidate_patch")
    if candidate_patch is not None:
        content = candidate_patch.encode("utf-8")
        patch_path = root / "candidate.patch"
        _atomic_write(patch_path, content)
        created["candidate_patch"] = {"name": "candidate.patch", "sha256": hashlib.sha256(content).hexdigest()}
        result["candidate_sha256"] = hashlib.sha256(content).hexdigest()
    manifest = {"job_id": job_id, "snapshot_id": snapshot_id,
                "snapshot_digest": (snapshot or {}).get("digest"),
                "repository_source": (snapshot or {}).get("source", {"kind": "zip"}),
                "original_commit": (snapshot or {}).get("commit"),
                "runner": request.runner, "mode": request.mode,
                "proposer": request.proposer,
                "model_provider": (result.get("model_usage") or {}).get("provider")
                or request.provider or request.proposer,
                "model_calls": (result.get("model_usage") or {}).get("requests", 0),
                "model_usage": result.get("model_usage"),
                "candidate_sha256": result.get("candidate_sha256"),
                "policy_evaluation": {key: result.get(key) for key in ("policy_ok", "policy", "failure_reason")},
                "reproduction_evidence": result.get("reproduction_after") or result.get("reproduction"),
                "regression_evidence": result.get("regression_after") or result.get("regression"),
                "final_status": result.get("verdict"), "verified": result.get("verified", False)}
    manifest_bytes = (json.dumps(manifest, sort_keys=True, indent=2, default=str) + "\n").encode("utf-8")
    _atomic_write(root / "attempt.json", manifest_bytes)
    created["manifest"] = {"name": "attempt.json", "sha256": hashlib.sha256(manifest_bytes).hexdigest()}
    report_bytes = (json.dumps(result, sort_keys=True, indent=2, default=str) + "\n").encode("utf-8")
    _atomic_write(root / "report.json", report_bytes)
    created["report"] = {"name": "report.json", "sha256": hashlib.sha256(report_bytes).hexdigest()}
    return created


def _atomic_write(path: Path, data: bytes) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("xb") as stream:
        stream.write(data)
        stream.flush()
        __import__("os").fsync(stream.fileno())
    temporary.replace(path)
