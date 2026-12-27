from __future__ import annotations

import ast

import pytest

from api.models import MappingUpdateProperty, SchemathesisOperation, SortedListProperty
from api.test_generation import generate_test


def test_mapping_property_test_is_bounded_and_uses_explicit_contract():
    generated = generate_test(MappingUpdateProperty(
        kind="mapping_update_property", module="task", function="update_task"))
    ast.parse(generated.source)
    assert generated.filename == "test_pathguard_property.py"
    assert generated.examples == 25
    assert "max_examples=25" in generated.source
    assert "derandomize=True" in generated.source and "database=None" in generated.source
    assert "if key not in changes" in generated.source
    assert "current_arg == before" in generated.source
    assert "case.call" not in generated.source
    assert generated.plan["strategy"] == "hypothesis_mapping_property"
    assert generated.plan["properties"] == ["input_not_mutated", "omitted_keys_preserved", "changes_applied"]


def test_schemathesis_recipe_selects_one_asgi_operation_and_is_bounded():
    generated = generate_test(SchemathesisOperation(
        kind="schemathesis_operation", app_module="app.main", app_attribute="app",
        method="PATCH", path="/tasks/{task_id}"))
    ast.parse(generated.source)
    assert generated.filename == "test_pathguard_api.py"
    assert generated.examples == 10
    assert "path='/tasks/{task_id}', method='PATCH'" in generated.source
    assert "from_asgi(\"/openapi.json\", _app)" in generated.source
    assert "case.call_and_validate()" in generated.source
    assert "max_examples=10" in generated.source and "deadline=1000" in generated.source
    assert generated.plan["target"] == "PATCH /tasks/{task_id}"
    assert generated.plan["oracle"] == "OpenAPI response schema and status"


def test_sort_property_plan_preserves_duplicates_and_only_claims_explicit_immutability():
    generated = generate_test(SortedListProperty(
        kind="sorted_list_property", module="math_utils", function="sort_numbers",
        input_parameter="numbers", assert_input_immutable=True))
    ast.parse(generated.source)
    assert generated.examples == 40
    assert "Counter(result) == Counter(before)" in generated.source
    assert "assert values == before" in generated.source
    assert generated.plan["properties"] == ["result_is_sorted", "input_multiset_preserved",
                                              "input_not_mutated"]


@pytest.mark.parametrize("recipe", [
    {"kind": "mapping_update_property", "module": "task;bad", "function": "update_task"},
    {"kind": "schemathesis_operation", "app_module": "app", "app_attribute": "app",
     "method": "GET", "path": "/../../outside"},
])
def test_generated_recipe_rejects_unsafe_imports_and_paths(recipe):
    from pydantic import ValidationError
    model = MappingUpdateProperty if recipe["kind"] == "mapping_update_property" else SchemathesisOperation
    with pytest.raises(ValidationError):
        model.model_validate(recipe)
