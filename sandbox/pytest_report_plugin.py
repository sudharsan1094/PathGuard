"""Runner-owned compact pytest evidence hook; repository code is never trusted as a reporter."""
from __future__ import annotations

import json
import sys

import pytest


_events: list[dict] = []
_collected: list[str] = []
_collection_failures = 0


def pytest_collection_finish(session):
    _collected[:] = [item.nodeid for item in session.items]


def pytest_collectreport(report):
    global _collection_failures
    if report.failed:
        _collection_failures += 1
        _events.append({"nodeid": str(report.nodeid), "phase": "collect", "outcome": "failed",
                        "failure_category": "collection"})


def pytest_runtest_logreport(report):
    if report.when not in {"setup", "call", "teardown"}:
        return
    category = None
    if report.failed:
        text = str(getattr(report, "longrepr", ""))
        if "AssertionError" in text or "assert " in text:
            category = "assertion"
        elif "ImportError" in text or "ModuleNotFoundError" in text:
            category = "import"
        elif "Timeout" in text or "timed out" in text:
            category = "timeout"
        else:
            category = "setup_or_runtime"
    outcome = "failed" if report.failed else "passed" if report.passed else "skipped"
    if getattr(report, "wasxfail", None):
        outcome = "xpassed" if report.passed else "xfailed"
    _events.append({"nodeid": str(report.nodeid), "phase": report.when,
                    "outcome": outcome,
                    "failure_category": category})


def pytest_sessionfinish(session, exitstatus):
    counts = {key: 0 for key in ("passed", "failed", "skipped", "xfailed", "xpassed", "deselected", "errors")}
    for report in _events:
        if report["phase"] == "call":
            counts[report["outcome"]] = counts.get(report["outcome"], 0) + 1
        elif report["phase"] in {"setup", "teardown"} and report["outcome"] == "failed":
            counts["errors"] += 1
        elif report["phase"] == "call" and report["outcome"] in {"xfailed", "xpassed"}:
            counts[report["outcome"]] += 1
    counts["errors"] += _collection_failures
    summary = {"schema": 1, "exitstatus": int(exitstatus), "collected_nodeids": _collected,
               "collection_failures": _collection_failures, "counts": counts, "events": _events}
    sys.stdout.write("\nPATHGUARD_PYTEST_REPORT=" + json.dumps(summary, separators=(",", ":")) + "\n")
    sys.stdout.flush()
