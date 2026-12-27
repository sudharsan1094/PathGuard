"""Constrained reproduction-test templates; generated code runs only in Docker."""
from __future__ import annotations

import re
from dataclasses import dataclass

from api.models import MappingUpdateProperty, SchemathesisOperation, SortedListProperty


@dataclass(frozen=True)
class GeneratedTest:
    filename: str
    source: str
    provenance: str
    examples: int
    plan: dict[str, object]


def _dotted_identifier(value: str, label: str) -> str:
    if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", value):
        raise ValueError(f"{label} must be a dotted Python identifier")
    return value


def generate_test(reproduction: MappingUpdateProperty | SortedListProperty |
                  SchemathesisOperation) -> GeneratedTest:
    if isinstance(reproduction, MappingUpdateProperty):
        module = _dotted_identifier(reproduction.module, "module")
        function = _dotted_identifier(reproduction.function, "function")
        source = f'''import importlib
from hypothesis import given, settings, strategies as st

_target = getattr(importlib.import_module({module!r}), {function!r})

@settings(max_examples=25, derandomize=True, database=None, deadline=1000)
@given(
    current=st.dictionaries(st.text(min_size=1, max_size=12), st.integers(), max_size=12),
    changes=st.dictionaries(st.text(min_size=1, max_size=12), st.integers(), max_size=12),
)
def test_pathguard_mapping_update_preserves_omitted_fields(current, changes):
    current_arg = dict(current)
    before = dict(current_arg)
    result = _target(current_arg, dict(changes))
    assert isinstance(result, dict)
    assert current_arg == before
    for key, value in current.items():
        if key not in changes:
            assert result.get(key) == value
    for key, value in changes.items():
        assert result.get(key) == value
'''
        return GeneratedTest(
            "test_pathguard_property.py", source,
            "explicit mapping-update preservation contract", 25,
            {"strategy": "hypothesis_mapping_property", "target": f"{module}.{function}",
             "properties": ["input_not_mutated", "omitted_keys_preserved", "changes_applied"],
             "examples": 25, "derandomized": True, "deadline_ms": 1000},
        )

    if isinstance(reproduction, SortedListProperty):
        module = _dotted_identifier(reproduction.module, "module")
        function = _dotted_identifier(reproduction.function, "function")
        parameter = _dotted_identifier(reproduction.input_parameter, "input_parameter")
        immutable = "    assert values == before\n" if reproduction.assert_input_immutable else ""
        properties = ["result_is_sorted", "input_multiset_preserved"]
        if reproduction.assert_input_immutable:
            properties.append("input_not_mutated")
        source = f'''import importlib
from collections import Counter
from hypothesis import given, settings, strategies as st

_target = getattr(importlib.import_module({module!r}), {function!r})

@settings(max_examples=40, derandomize=True, database=None, deadline=1000)
@given(values=st.lists(st.integers(min_value=-1000000, max_value=1000000), max_size=50))
def test_pathguard_sort_properties(values):
    before = list(values)
    result = _target(values)
    assert result == sorted(before)
    assert Counter(result) == Counter(before)
{immutable}'''
        return GeneratedTest(
            "test_pathguard_sort_property.py", source,
            "mathematical integer sorting contract", 40,
            {"strategy": "hypothesis_integer_list", "target": f"{module}.{function}",
             "properties": properties, "input_strategy": "lists of integers [-1000000, 1000000], max_size=50",
             "expected_behavior_source": "integer sorting preserves ascending order and multiplicity",
             "examples": 40, "derandomized": True, "deadline_ms": 1000},
        )

    module = _dotted_identifier(reproduction.app_module, "app_module")
    attribute = _dotted_identifier(reproduction.app_attribute, "app_attribute")
    path = reproduction.path
    if (not path.startswith("/") or "\n" in path or "\r" in path or ".." in path
            or not re.fullmatch(r"/[A-Za-z0-9_./{}-]*", path)):
        raise ValueError("Schemathesis path must be a safe absolute OpenAPI path")
    source = f'''import importlib
import schemathesis
from hypothesis import settings

_app = getattr(importlib.import_module({module!r}), {attribute!r})
_schema = schemathesis.openapi.from_asgi("/openapi.json", _app).include(
    path={path!r}, method={reproduction.method!r}
)

@_schema.parametrize()
@settings(max_examples=10, derandomize=True, database=None, deadline=1000)
def test_pathguard_selected_asgi_operation(case):
    case.call_and_validate()
'''
    return GeneratedTest(
        "test_pathguard_api.py", source,
        f"OpenAPI {reproduction.method} {path} via in-process ASGI", 10,
        {"strategy": "schemathesis_openapi_operation", "target": f"{reproduction.method} {path}",
         "oracle": "OpenAPI response schema and status", "examples": 10,
         "derandomized": True, "deadline_ms": 1000},
    )
