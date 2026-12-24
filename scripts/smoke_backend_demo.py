"""Run the documented ZIP acceptance case through a real local HTTP server and Docker."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


PATCH_A = """diff --git a/task.py b/task.py
--- a/task.py
+++ b/task.py
@@ -2,6 +2,4 @@
     \"\"\"Return an updated copy. Omitted fields retain their previous values.\"\"\"
     result = dict(current)
     result.update(changes)
-    if \"title\" not in changes:
-        result[\"title\"] = \"Untitled\"
     return result
"""

PATCH_B = """diff --git a/task.py b/task.py
--- a/task.py
+++ b/task.py
@@ -1,7 +1,5 @@
 def update_task(current, changes):
     \"\"\"Return an updated copy. Omitted fields retain their previous values.\"\"\"
     result = dict(current)
-    result.update(changes)
-    if \"title\" not in changes:
-        result[\"title\"] = \"Untitled\"
+    result.update({key: value for key, value in changes.items() if key != \"title\"})
     return result
"""

REPRO_SOURCE = """from task import update_task


def test_status_only():
    assert update_task({\"title\": \"Learn Java\", \"status\": \"open\"}, {\"status\": \"done\"}) == {
        \"title\": \"Learn Java\", \"status\": \"done\"
    }
"""

REPRO_CALL = {"kind": "python_call", "module": "task", "function": "update_task",
              "args": [{"title": "Learn Java", "status": "open"}, {"status": "done"}],
              "expected": {"title": "Learn Java", "status": "done"}}


def wait_job(client: httpx.Client, headers: dict, job_id: str, timeout: float = 240) -> dict:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        response = client.get(f"/v1/jobs/{job_id}", headers=headers)
        response.raise_for_status()
        job = response.json()
        if job["state"] in {"completed", "failed", "cancelled"}:
            return job
        time.sleep(0.8)
    raise TimeoutError("Backend demo job did not finish before its deadline.")


def submit(client, headers, snapshot_id, reproduction, patch, *, key):
    body = {"snapshot_id": snapshot_id, "mode": "verify", "runner": "python-pytest",
            "bug_description": "A status-only update resets the original title.",
            "reproduction": reproduction, "candidate_patch": patch, "allow_remote": False}
    response = client.post("/v1/jobs", headers={**headers, "Idempotency-Key": key}, json=body)
    response.raise_for_status()
    result = wait_job(client, headers, response.json()["job_id"])
    artifacts = result.get("result", {}).get("artifacts", {})
    patch_ref = artifacts.get("candidate_patch")
    report_ref = artifacts.get("report")
    manifest_ref = artifacts.get("manifest")
    if not all((patch_ref, report_ref, manifest_ref)):
        raise RuntimeError("Required attempt artifacts are missing.")
    exact_patch = client.get(f"/v1/jobs/{result['job_id']}/artifacts/candidate_patch", headers=headers)
    exact_patch.raise_for_status()
    patch_hash = hashlib.sha256(exact_patch.content).hexdigest()
    if exact_patch.content != patch.encode("utf-8") or patch_hash != patch_ref["sha256"]:
        raise RuntimeError("Persisted candidate patch did not match the submitted diff and SHA-256.")
    for kind, reference in (("report", report_ref), ("manifest", manifest_ref)):
        item = client.get(f"/v1/jobs/{result['job_id']}/artifacts/{kind}", headers=headers)
        item.raise_for_status()
        if hashlib.sha256(item.content).hexdigest() != reference["sha256"]:
            raise RuntimeError(f"Persisted {kind} artifact hash did not match the API result.")
    result["artifact_patch_sha256"] = patch_hash
    return result


async def verify_mcp_snapshot(snapshot_id: str) -> dict:
    env = {key: value for key, value in os.environ.items()
           if key not in {"GEMINI_API_KEY", "GROQ_API_KEY", "PATHGUARD_API_TOKEN"}}
    server = StdioServerParameters(command=sys.executable, args=["-m", "mcp_servers.sandbox_mcp"],
                                   cwd=str(Path(__file__).resolve().parents[1]), env=env)
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            discovered = {tool.name for tool in (await session.list_tools()).tools}
            if "verify_snapshot_candidate" not in discovered:
                raise RuntimeError("Shared MCP snapshot tool was not discovered.")
            response = await asyncio.wait_for(session.call_tool("verify_snapshot_candidate", {
                "snapshot_id": snapshot_id, "reproduction": REPRO_CALL, "candidate_patch": PATCH_A,
                "bug_description": "A status-only update resets the original title.",
            }, read_timeout_seconds=timedelta(seconds=240)), timeout=240)
            if response.isError:
                raise RuntimeError("MCP snapshot verification returned an error.")
            payload = getattr(response, "structuredContent", None)
            if not isinstance(payload, dict):
                for item in response.content:
                    if getattr(item, "text", None):
                        try:
                            payload = json.loads(item.text)
                            break
                        except json.JSONDecodeError:
                            continue
            if not isinstance(payload, dict):
                raise RuntimeError("MCP snapshot verification returned no structured result.")
            return {"tool": "verify_snapshot_candidate", "verdict": payload.get("verdict"),
                    "verified": payload.get("verified"), "policy_ok": payload.get("policy_ok")}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("zip", type=Path, help="Path to PathGuard-Demo.zip")
    parser.add_argument("--port", type=int, default=int(os.getenv("PATHGUARD_API_PORT", "8765")))
    args = parser.parse_args()
    token = os.getenv("PATHGUARD_API_TOKEN")
    if not token or len(token) < 24:
        print("BLOCKED: set PATHGUARD_API_TOKEN to a private value of at least 24 characters.")
        return 2
    archive = args.zip.resolve(strict=True)
    before = hashlib.sha256(archive.read_bytes()).hexdigest()
    address = f"http://127.0.0.1:{args.port}"
    headers = {"Authorization": f"Bearer {token}"}
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", args.port)) == 0:
            server = None
        else:
            env = os.environ.copy()
            env["PATHGUARD_API_HOST"] = "127.0.0.1"
            env["PATHGUARD_API_PORT"] = str(args.port)
            server = subprocess.Popen([sys.executable, "-m", "uvicorn", "api.app:app", "--host", "127.0.0.1",
                                       "--port", str(args.port), "--workers", "1", "--no-access-log"],
                                      env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=address, timeout=30) as client:
            deadline = time.monotonic() + 20
            while True:
                try:
                    health = client.get("/health")
                    if health.status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                if time.monotonic() >= deadline or (server and server.poll() is not None):
                    print("BLOCKED: local PathGuard API did not start.")
                    return 2
                time.sleep(0.2)
            upload = client.post("/v1/snapshots/zip", headers=headers,
                                 files={"file": (archive.name, archive.read_bytes(), "application/zip")})
            upload.raise_for_status()
            snapshot_id = upload.json()["snapshot_id"]
            jobs = [
                ("source_repro_candidate_a", submit(client, headers, snapshot_id,
                    {"kind": "test_source", "filename": "tests/test_repro_pathguard.py", "source": REPRO_SOURCE},
                    PATCH_A, key="pathguard-demo-source-a-" + snapshot_id[-8:])),
                ("python_call_candidate_a", submit(client, headers, snapshot_id, REPRO_CALL, PATCH_A,
                                                     key="pathguard-demo-call-a-" + snapshot_id[-8:])),
                ("candidate_b_regression", submit(client, headers, snapshot_id, REPRO_CALL, PATCH_B,
                                                    key="pathguard-demo-call-b-" + snapshot_id[-8:])),
                ("protected_test_patch", submit(client, headers, snapshot_id, REPRO_CALL,
                    PATCH_A.replace("a/task.py b/task.py", "a/tests/test_task.py b/tests/test_task.py")
                            .replace("--- a/task.py", "--- a/tests/test_task.py")
                            .replace("+++ b/task.py", "+++ b/tests/test_task.py"),
                    key="pathguard-demo-protected-test-" + snapshot_id[-8:])),
            ]
            expected = {"source_repro_candidate_a": "verified", "python_call_candidate_a": "verified",
                        "candidate_b_regression": "regression_failed", "protected_test_patch": "policy_rejected"}
            summary = []
            for name, job in jobs:
                verdict = job.get("verdict")
                print(f"{name}: {verdict} (state={job['state']})")
                summary.append({"scenario": name, "verdict": verdict, "state": job["state"],
                                "candidate_sha256": job.get("result", {}).get("candidate_sha256"),
                                "elapsed_ms": job.get("result", {}).get("elapsed_ms")})
                if verdict != expected[name]:
                    print(f"FAIL: expected {expected[name]} for {name}.")
                    return 1
            mcp_result = asyncio.run(verify_mcp_snapshot(snapshot_id))
            print(f"MCP {mcp_result['tool']}: {mcp_result['verdict']}")
            if mcp_result["verdict"] != "verified" or not mcp_result["verified"]:
                print("FAIL: shared MCP verification did not verify Candidate A.")
                return 1
            final = hashlib.sha256(archive.read_bytes()).hexdigest()
            if final != before:
                print("FAIL: supplied ZIP hash changed during the run.")
                return 1
            report = {"snapshot_id": snapshot_id, "zip_sha256_before": before,
                      "zip_sha256_after": final, "scenarios": summary, "mcp": mcp_result}
            print(json.dumps(report, indent=2))
            return 0
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
