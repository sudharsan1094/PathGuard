"""Run supported automatic test-plan recipes against three temporary Python projects in Docker."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from api.models import SchemathesisOperation, SortedListProperty, TestPlanRequest
from api.planner import plan_test
from api.repository_analysis import analyze_repository
from api.test_generation import generate_test
from core.config import Settings
from core.sandbox import DockerSandbox

ROOT = Path(__file__).resolve().parents[1]


def failure_evidence(result) -> dict | None:
    if result.status != "failed":
        return None
    report = result.pytest_report or {}
    return {
        "stdout_tail": result.stdout_tail,
        "stderr_tail": result.stderr_tail,
        "failed_events": [event for event in report.get("events", [])
                          if event.get("outcome") == "failed"],
    }


def main() -> int:
    settings = Settings(target_repos=ROOT / "target_repos")
    sandbox = DockerSandbox(settings)
    outcomes = []
    with tempfile.TemporaryDirectory(prefix="pathguard-plan-eval-", dir=settings.target_repos) as temp:
        projects = Path(temp)
        # Project A: mathematical sorting with a duplicate-dropping implementation.
        a = projects / "utility_sort"
        a.mkdir()
        (a / "sort_utils.py").write_text(
            "def sort_numbers(values: list[int]) -> list[int]:\n"
            "    return sorted(set(values))\n", encoding="utf-8")
        summary = analyze_repository(a, settings)
        plan = plan_test(summary, TestPlanRequest(
            bug_description="sort_numbers drops duplicate values", target_symbol="sort_numbers"))
        generated = generate_test(SortedListProperty.model_validate(plan.reproduction))
        test_a = sandbox.run_pytest(a, [generated.filename], files={generated.filename: generated.source})
        outcomes.append({"project": "utility_sort", "strategy": plan.strategy,
                         "expected": "generated property catches duplicate loss",
                         "status": test_a.status, "summary": test_a.summary,
                         "nodeids": (test_a.pytest_report or {}).get("collected_nodeids", []),
                         "failure_evidence": failure_evidence(test_a)})

        # Project B: an application contract represented by a named existing pytest test.
        b = projects / "partial_update"
        (b / "tests").mkdir(parents=True)
        (b / "task.py").write_text(
            "def update_task(task: dict, changes: dict) -> dict:\n"
            "    result = {'title': 'Default title', **changes}\n"
            "    return result\n", encoding="utf-8")
        (b / "tests" / "test_update_task.py").write_text(
            "from task import update_task\n\n"
            "def test_update_only_status_preserves_title():\n"
            "    original = {'title': 'Keep this title', 'status': 'open'}\n"
            "    assert update_task(original, {'status': 'done'}) == {\n"
            "        'title': 'Keep this title', 'status': 'done'}\n", encoding="utf-8")
        plan_b = plan_test(analyze_repository(b, settings), TestPlanRequest(
            bug_description="status-only update resets the task title"))
        test_b = sandbox.run_pytest(b, [plan_b.reproduction["node_id"]])
        outcomes.append({"project": "partial_update", "strategy": plan_b.strategy,
                         "expected": "existing contract test catches reset title",
                         "status": test_b.status, "summary": test_b.summary,
                         "nodeids": (test_b.pytest_report or {}).get("collected_nodeids", []),
                         "failure_evidence": failure_evidence(test_b)})

        # Project C: direct FastAPI route tested in-process through Schemathesis.
        c = projects / "fastapi_service"
        c.mkdir()
        (c / "app.py").write_text(
            "from fastapi import FastAPI\napp = FastAPI()\n"
            "@app.get('/items/{item_id}')\n"
            "def get_item(item_id: int) -> dict[str, int]: return {'item_id': item_id}\n",
            encoding="utf-8")
        plan_c = plan_test(analyze_repository(c, settings), TestPlanRequest(
            bug_description="test GET /items/{item_id} API endpoint"))
        generated_c = generate_test(SchemathesisOperation.model_validate(plan_c.reproduction))
        test_c = sandbox.run_pytest(c, [generated_c.filename], files={generated_c.filename: generated_c.source})
        outcomes.append({"project": "fastapi_service", "strategy": plan_c.strategy,
                         "expected": "OpenAPI operation conformance test passes",
                         "status": test_c.status, "summary": test_c.summary,
                         "nodeids": (test_c.pytest_report or {}).get("collected_nodeids", []),
                         "failure_evidence": failure_evidence(test_c)})

    expected = ["failed", "failed", "passed"]
    passed = all(item["status"] == status for item, status in zip(outcomes, expected))
    result = {"projects": len(outcomes), "passed_expectations": passed,
              "docker_network_disabled": True, "outcomes": outcomes}
    output = ROOT / "evals" / "test_planning_multi_project_results.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
