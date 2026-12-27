from __future__ import annotations

from api.models import TestPlanRequest
from api.planner import plan_test
from api.repository_analysis import analyze_repository
from core.config import Settings


def _repo(tmp_path, files):
    root = tmp_path / "targets"
    repo = root / "sample"
    repo.mkdir(parents=True)
    for name, source in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    settings = Settings(target_repos=root)
    return repo, analyze_repository(repo, settings)


def test_planner_selects_sort_property_from_int_list_signature_and_explicit_target(tmp_path):
    _, summary = _repo(tmp_path, {"math_utils.py":
        "def sort_numbers(values: list[int]) -> list[int]:\n    return sorted(values)\n"})
    plan = plan_test(summary, TestPlanRequest(
        bug_description="sort_numbers drops duplicates", target_symbol="sort_numbers"))
    assert plan.status == "ready" and plan.strategy == "hypothesis"
    assert plan.properties == ("result is ascending", "result preserves duplicate count and all input values")
    assert plan.reproduction["kind"] == "sorted_list_property"
    assert plan.expected_behavior_source == "established mathematical sorting properties"


def test_planner_uses_related_existing_test_as_contract(tmp_path):
    _, summary = _repo(tmp_path, {
        "task.py": "def update_task(task, changes): return {**task, **changes}\n",
        "tests/test_update_task.py": "def test_update_only_status():\n    assert True\n",
        "tests/test_create_task.py": "def test_create_task():\n    assert True\n",
    })
    plan = plan_test(summary, TestPlanRequest(
        bug_description="status-only update resets the task title"))
    assert plan.status == "ready" and plan.strategy == "existing_pytest"
    assert plan.reproduction["node_id"] == "tests/test_update_task.py::test_update_only_status"


def test_planner_breaks_ambiguous_update_test_match_using_bug_phrase_order(tmp_path):
    _, summary = _repo(tmp_path, {
        "task.py": "def update_task(task, changes): return {**task, **changes}\n",
        "tests/test_update_task.py": (
            "def test_update_only_status():\n    assert update_task({}, {'status': 'done'})\n"
            "def test_update_only_title():\n    assert update_task({}, {'title': 'new'})\n"),
    })
    plan = plan_test(summary, TestPlanRequest(
        bug_description="Updating only a task status resets the existing title and description"))
    assert plan.status == "ready"
    assert plan.reproduction["node_id"] == "tests/test_update_task.py::test_update_only_status"


def test_planner_does_not_select_related_test_without_assertions(tmp_path):
    _, summary = _repo(tmp_path, {
        "task.py": "def update_task(task, changes): return {**task, **changes}\n",
        "tests/test_update_task.py": "def test_update_only_status():\n    run_update()\n",
    })
    plan = plan_test(summary, TestPlanRequest(
        bug_description="status-only update resets the task title"))
    assert plan.status == "needs_input"


def test_planner_selects_single_direct_fastapi_operation(tmp_path):
    _, summary = _repo(tmp_path, {"app.py":
        "from fastapi import FastAPI\napp = FastAPI()\n"
        "@app.get('/items/{item_id}')\ndef get_item(item_id: int) -> dict[str, int]:\n"
        "    return {'item_id': item_id}\n"})
    plan = plan_test(summary, TestPlanRequest(bug_description="test the GET /items/{item_id} API endpoint"))
    assert plan.status == "ready" and plan.strategy == "schemathesis"
    assert plan.reproduction["method"] == "GET"
    assert plan.reproduction["path"] == "/items/{item_id}"
    assert "do not establish" in plan.assumptions[0]


def test_planner_returns_needs_input_when_contract_and_target_are_unclear(tmp_path):
    _, summary = _repo(tmp_path, {"task.py": "def transform(value): return value\n"})
    plan = plan_test(summary, TestPlanRequest(bug_description="Something looks wrong"))
    assert plan.status == "needs_input"
    assert plan.needs_input
