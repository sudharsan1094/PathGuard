"""Conservative static test planning from explicit requests and repository contracts."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from api.models import (ExistingNode, SchemathesisOperation, SortedListProperty,
                        TestPlanRequest)
from api.repository_analysis import FunctionInfo, RepositorySummary

_STOP = {"the", "a", "an", "of", "for", "to", "in", "and", "or", "is", "are", "was",
         "were", "with", "when", "should", "must", "can", "could", "it", "this", "that",
         "bug", "issue", "problem", "test", "function", "code", "pathguard"}


@dataclass(frozen=True)
class TestPlan:
    status: str
    strategy: str | None
    target_file: str | None
    target_symbol: str | None
    input_strategy: str | None
    expected_behavior: str | None
    properties: tuple[str, ...]
    expected_behavior_source: str | None
    required_fixtures: tuple[str, ...]
    execution_limits: dict[str, int]
    assumptions: tuple[str, ...]
    expected_failure_category: str | None
    reproduction: dict | None
    needs_input: str | None

    def to_payload(self) -> dict:
        return asdict(self)


def plan_test(summary: RepositorySummary, request: TestPlanRequest, *,
              max_examples: int = 40, deadline_ms: int = 1_000) -> TestPlan:
    """Select a justified existing test or one supported pure-function property recipe."""
    if not summary.python_files:
        return _empty("unsupported", "No Python source was found in the immutable snapshot.")
    tokens = _tokens(" ".join((request.bug_description, request.expected_behavior or "")))
    candidate_functions = [item for item in summary.functions if not item.is_test]
    if request.target_file:
        candidate_functions = [item for item in candidate_functions
                               if item.file_path == request.target_file.replace("\\", "/")]
    if request.target_symbol:
        candidate_functions = [item for item in candidate_functions
                               if item.name == request.target_symbol]
    else:
        named = [item for item in candidate_functions
                 if _tokens(item.name) & tokens]
        if named:
            candidate_functions = named

    sorted_candidates = [item for item in candidate_functions
                         if ("sort" in _tokens(item.name) or "sorted" in _tokens(item.name))
                         and _integer_list_signature(item)]
    sort_intent = bool(tokens & {"sort", "sorted", "sorting", "order", "ordered"})
    if sort_intent and len(sorted_candidates) == 1:
        function = sorted_candidates[0]
        module = function.module
        parameter = function.parameters[0][0]
        immutable = bool(request.expected_behavior and
                         re.search(r"\b(unchanged|not mutate|without mutation|immutable)\b",
                                   request.expected_behavior, re.IGNORECASE))
        recipe = SortedListProperty(kind="sorted_list_property", module=module,
                                    function=function.name, input_parameter=parameter,
                                    assert_input_immutable=immutable)
        props = ["result is ascending", "result preserves duplicate count and all input values"]
        if immutable:
            props.append("input remains unchanged (explicit expected behavior)")
        return TestPlan(
            "ready", "hypothesis", function.file_path, function.name,
            "lists of integers [-1000000, 1000000], length 0..50",
            request.expected_behavior or "Return the input integers in ascending order, preserving multiplicity.",
            tuple(props), "established mathematical sorting properties",
            (), {"examples": max_examples, "deadline_ms": deadline_ms, "timeout_seconds": 30},
            ("The function accepts one list[int] parameter and returns a list[int].",
             "Input immutability is not asserted unless the caller states it explicitly."),
            "assertion", recipe.model_dump(mode="json"), None,
        )

    route_intent = bool(tokens & {"api", "endpoint", "request", "response", "schema", "route"})
    candidate_routes = [route for route in summary.routes
                        if (not request.target_symbol or route.function == request.target_symbol)
                        and (not request.target_file or route.module.replace(".", "/") + ".py"
                             == request.target_file.replace("\\", "/"))]
    if not request.target_symbol:
        matching_routes = [route for route in candidate_routes
                           if route.function.casefold() in request.bug_description.casefold()
                           or route.path.casefold() in request.bug_description.casefold()]
        if matching_routes:
            candidate_routes = matching_routes
    if route_intent and len(candidate_routes) == 1:
        route = candidate_routes[0]
        recipe = SchemathesisOperation(kind="schemathesis_operation", app_module=route.module,
                                       app_attribute=route.app_attribute, method=route.method,
                                       path=route.path)
        return TestPlan(
            "ready", "schemathesis", route.module.replace(".", "/") + ".py", route.function,
            "Schemathesis-generated requests constrained by the route's OpenAPI schema",
            request.expected_behavior or "Validate requests and responses against the published OpenAPI schema.",
            ("request parameter and body schema", "response status and schema"),
            "FastAPI-generated OpenAPI schema", ("in-process ASGI app",),
            {"examples": 10, "deadline_ms": deadline_ms, "timeout_seconds": 30},
            ("OpenAPI response contracts do not establish application-specific business behavior.",),
            "assertion", recipe.model_dump(mode="json"), None,
        )

    test_candidates = [item for item in summary.functions if item.is_test and item.has_assertion
                       and item.name.startswith("test_")]
    if request.target_file and (request.target_file.rsplit("/", 1)[-1].startswith("test_")
                                or request.target_file.endswith("_test.py")):
        related_tests = [item for item in test_candidates
                         if item.file_path == request.target_file.replace("\\", "/")]
    else:
        query_text = " ".join((request.bug_description, request.expected_behavior or ""))
        scored = [(_existing_test_score(item.name, query_text), item)
                  for item in test_candidates]
        best = max((score for score, _ in scored), default=0)
        related_tests = [item for score, item in scored if score == best and score > 0]
    if request.target_symbol:
        related_tests = [item for item in related_tests
                         if request.target_symbol.casefold() in item.name.casefold()]
    if len(related_tests) == 1:
        test = related_tests[0]
        return TestPlan(
            "ready", "existing_pytest", test.file_path, test.name, "existing deterministic cases",
            request.expected_behavior or "The existing test's assertions define the expected behavior.",
            ("existing test assertions",), f"existing test: {test.file_path}::{test.name}",
            ("existing fixtures and dependencies declared by the repository",),
            {"examples": 1, "deadline_ms": deadline_ms, "timeout_seconds": 30},
            ("The selected existing test is the behavioral oracle; repository code is not executed during planning.",),
            "assertion", ExistingNode(kind="existing_node",
                                      node_id=f"{test.file_path}::{test.name}").model_dump(mode="json"),
            None,
        )
    if not candidate_functions:
        return _empty("needs_input", "Name the function or API operation PathGuard should test.")
    return _empty("needs_input",
                  "Which function or API operation should PathGuard test, and what result should it produce?")


def _integer_list_signature(function: FunctionInfo) -> bool:
    if len(function.parameters) != 1:
        return False
    annotation = (function.parameters[0][1] or "").replace(" ", "").casefold()
    result = (function.return_type or "").replace(" ", "").casefold()
    return annotation in {"list[int]", "list[builtins.int]"} and result in {
        "list[int]", "list[builtins.int]"}


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z]+|\d+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).casefold())
    return {word for word in words if word not in _STOP and len(word) > 1}


def _existing_test_score(name: str, query: str) -> int:
    """Score test identifiers with a small bonus for matching adjacent intent words."""
    query_words = [word for word in re.findall(
        r"[a-z]+|\d+", re.sub(r"([a-z])([A-Z])", r"\1 \2", query).casefold())
        if word not in _STOP and len(word) > 1]
    name_words = [word for word in re.findall(
        r"[a-z]+|\d+", re.sub(r"([a-z])([A-Z])", r"\1 \2", name).casefold())
        if word not in _STOP and len(word) > 1]
    score = len(set(query_words) & set(name_words))
    positions: dict[str, list[int]] = {}
    for index, word in enumerate(query_words):
        positions.setdefault(word, []).append(index)
    for left, right in zip(name_words, name_words[1:]):
        if left == right or left not in positions or right not in positions:
            continue
        if any(abs(a - b) <= 2 for a in positions[left] for b in positions[right]):
            score += 2
    return score


def _empty(status: str, question: str) -> TestPlan:
    return TestPlan(status, None, None, None, None, None, (), None, (),
                    {"examples": 0, "deadline_ms": 0, "timeout_seconds": 0}, (), None, None,
                    question if status == "needs_input" else None)
