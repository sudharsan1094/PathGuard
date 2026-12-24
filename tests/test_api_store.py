from __future__ import annotations

import hashlib
import json

import pytest

from api.store import JobStore


def test_job_store_idempotency_claim_and_cancel(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3")
    store.save_snapshot({"snapshot_id": "snap_" + "a" * 32, "path": str(tmp_path / "repo"), "digest": "d", "source": {}})
    request = {"mode": "test"}
    digest = hashlib.sha256(json.dumps(request, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    job, created = store.submit("snap_" + "a" * 32, request, digest, "key-one", 2)
    repeated, repeated_created = store.submit("snap_" + "a" * 32, request, digest, "key-one", 2)
    assert created and not repeated_created and repeated["id"] == job["id"]
    with pytest.raises(ValueError, match="idempotency_conflict"):
        store.submit("snap_" + "a" * 32, {"mode": "verify"}, "other", "key-one", 2)
    assert store.cancel(job["id"]) == (True, "cancelled")


def test_job_store_claim_is_transactional_and_updates_terminal_result(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3")
    store.save_snapshot({"snapshot_id": "snap_" + "c" * 32, "path": str(tmp_path / "repo"), "digest": "d", "source": {}})
    store.submit("snap_" + "c" * 32, {"mode": "test"}, "digest", None, 2)
    job = store.claim()
    assert job["state"] == "running"
    assert store.claim() is None
    store.update(job["id"], state="completed", stage="complete", result={"verdict": "tests_passed"})
    assert store.get(job["id"])["result"]["verdict"] == "tests_passed"
