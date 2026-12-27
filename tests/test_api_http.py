from __future__ import annotations

import io
import time
import zipfile
import shutil
import subprocess

from fastapi.testclient import TestClient

from api.app import _resolve_docker_cli, create_app
from api.store import JobStore
from core.config import Settings
import pytest


def _zip():
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as zf:
        zf.writestr("demo/task.py", "def update_task(current, changes):\n    return {**current, **changes}\n")
        zf.writestr("demo/tests/test_task.py", "def test_example(): assert True\n")
    return output.getvalue()


def test_windows_docker_cli_resolution_appends_executable_suffix(tmp_path):
    executable = tmp_path / "docker.exe"
    executable.write_bytes(b"test")
    assert _resolve_docker_cli(str(tmp_path / "docker"), windows=True) == str(executable)


def test_authenticated_upload_job_poll_and_artifact_download(tmp_path):
    settings = Settings(target_repos=tmp_path / "targets", snapshot_root=tmp_path / "snapshots",
                        artifact_root=tmp_path / "artifacts", api_token="local-test-token-0123456789abcdef",
                        api_max_upload_bytes=50_000)
    store = JobStore(tmp_path / "jobs.sqlite3")
    calls = []

    def executor(request, snapshot, settings):
        calls.append((request.mode, snapshot["snapshot_id"]))
        return {"verdict": "verified", "verified": True, "policy_ok": True,
                "reproduced_before": True, "repro_passes_after": True, "regression_green": True}

    app = create_app(settings, store=store, job_executor=executor)
    headers = {"Authorization": f"Bearer {settings.api_token}"}
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/v1/capabilities").status_code == 401
        upload = client.post("/v1/snapshots/zip", headers=headers,
                             files={"file": ("demo.zip", _zip(), "application/zip")})
        assert upload.status_code == 201, upload.text
        snapshot_id = upload.json()["snapshot_id"]
        body = {"snapshot_id": snapshot_id, "mode": "verify", "candidate_patch": "diff --git a/task.py b/task.py\n" +
                "--- a/task.py\n+++ b/task.py\n@@ -1 +1 @@\n-a\n+b\n",
                "reproduction": {"kind": "python_call", "module": "task", "function": "update_task",
                                 "args": [{}, {}], "expected": {}}}
        first = client.post("/v1/jobs", headers={**headers, "Idempotency-Key": "stable-1"}, json=body)
        second = client.post("/v1/jobs", headers={**headers, "Idempotency-Key": "stable-1"}, json=body)
        assert first.status_code == 202 and second.json()["reused"] is True
        job_id = first.json()["job_id"]
        deadline = time.time() + 3
        while time.time() < deadline:
            result = client.get(f"/v1/jobs/{job_id}", headers=headers).json()
            if result["state"] in {"completed", "failed"}:
                break
            time.sleep(0.02)
        assert result["verdict"] == "verified"
        download = client.get(f"/v1/jobs/{job_id}/artifacts/candidate_patch", headers=headers)
        assert download.status_code == 200 and download.text == body["candidate_patch"]
        manifest = client.get(f"/v1/jobs/{job_id}/artifacts/manifest", headers=headers)
        assert manifest.status_code == 200
        assert manifest.json()["candidate_sha256"] == result["result"]["candidate_sha256"]
        assert calls == [("verify", snapshot_id)]


def test_zip_snapshot_metadata_persists_across_store_restart(tmp_path):
    settings = Settings(snapshot_root=tmp_path / "snapshots", artifact_root=tmp_path / "artifacts",
                        api_token="local-test-token-0123456789abcdef", api_max_upload_bytes=50_000)
    database = tmp_path / "jobs.sqlite3"
    headers = {"Authorization": f"Bearer {settings.api_token}"}
    with TestClient(create_app(settings, store=JobStore(database)),
                    base_url="http://127.0.0.1") as client:
        response = client.post("/v1/snapshots/zip", headers=headers,
                               files={"file": ("demo.zip", _zip(), "application/zip")})
        assert response.status_code == 201, response.text
        snapshot_id = response.json()["snapshot_id"]

    # Reopen the SQLite store and API process surface; the snapshot must still validate on disk.
    with TestClient(create_app(settings, store=JobStore(database)),
                    base_url="http://127.0.0.1") as reopened:
        metadata = reopened.get(f"/v1/snapshots/{snapshot_id}", headers=headers)
        assert metadata.status_code == 200, metadata.text
        assert metadata.json()["snapshot_id"] == snapshot_id
        analysis = reopened.get(f"/v1/snapshots/{snapshot_id}/analysis", headers=headers)
        assert analysis.status_code == 200, analysis.text
        assert "task.py" in analysis.json()["python_files"]


def test_http_rejects_untrusted_host_and_missing_snapshot(tmp_path):
    settings = Settings(snapshot_root=tmp_path / "snapshots", artifact_root=tmp_path / "artifacts",
                        api_token="local-test-token-0123456789abcdef")
    app = create_app(settings, store=JobStore(tmp_path / "jobs.sqlite3"))
    with TestClient(app, base_url="http://127.0.0.1") as client:
        bad_host = client.get("/health", headers={"Host": "attacker.invalid"})
        assert bad_host.status_code == 400
        missing = client.post("/v1/jobs", headers={"Authorization": f"Bearer {settings.api_token}"},
                              json={"snapshot_id": "snap_" + "f" * 32, "mode": "test"})
        assert missing.status_code == 404
        invalid = client.post("/v1/jobs", headers={"Authorization": f"Bearer {settings.api_token}"},
                              json={"snapshot_id": "not-a-snapshot", "mode": "test",
                                    "private_test_value": "never echo this"})
        assert invalid.status_code == 422
        assert "never echo this" not in invalid.text


def test_http_snapshot_analysis_and_test_plan_are_authenticated_and_static(tmp_path):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("demo/app.py", "from fastapi import FastAPI\napp = FastAPI()\n"
                         "@app.get('/health')\ndef health() -> dict[str, str]: return {'status': 'ok'}\n")
    settings = Settings(target_repos=tmp_path / "targets", snapshot_root=tmp_path / "snapshots",
                        artifact_root=tmp_path / "artifacts",
                        api_token="local-test-token-0123456789abcdef")
    app = create_app(settings, store=JobStore(tmp_path / "jobs.sqlite3"))
    headers = {"Authorization": f"Bearer {settings.api_token}"}
    with TestClient(app, base_url="http://127.0.0.1") as client:
        upload = client.post("/v1/snapshots/zip", headers=headers,
                             files={"file": ("demo.zip", data.getvalue(), "application/zip")})
        assert upload.status_code == 201
        snapshot_id = upload.json()["snapshot_id"]
        inspection = client.get(f"/v1/snapshots/{snapshot_id}", headers=headers)
        assert inspection.status_code == 200 and inspection.json()["file_count"] == 1
        analysis = client.get(f"/v1/snapshots/{snapshot_id}/analysis", headers=headers)
        assert analysis.status_code == 200
        assert analysis.json()["fastapi_apps"] == [["app", "app"]]
        plan = client.post(f"/v1/snapshots/{snapshot_id}/test-plans", headers=headers,
                           json={"bug_description": "test GET /health API endpoint"})
        assert plan.status_code == 200
        assert plan.json()["plan"]["status"] == "ready"
        assert plan.json()["plan"]["strategy"] == "schemathesis"


@pytest.mark.docker
def test_http_active_job_cancellation_stops_docker_runner(tmp_path):
    if not shutil.which("docker") or subprocess.run(["docker", "info"], capture_output=True, timeout=10).returncode:
        pytest.skip("Docker daemon is unavailable")
    if subprocess.run(["docker", "image", "inspect", "pathguard-runner"], capture_output=True, timeout=10).returncode:
        pytest.skip("pathguard-runner image is unavailable")
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as zf:
        zf.writestr("slow/test_wait.py", "import time\ndef test_wait(): time.sleep(20)\n")
    settings = Settings(snapshot_root=tmp_path / "snapshots", artifact_root=tmp_path / "artifacts",
                        api_token="local-test-token-0123456789abcdef", docker_image="pathguard-runner",
                        max_timeout_s=60)
    store = JobStore(tmp_path / "jobs.sqlite3")
    app = create_app(settings, store=store)
    headers = {"Authorization": f"Bearer {settings.api_token}"}
    with TestClient(app, base_url="http://127.0.0.1") as client:
        upload = client.post("/v1/snapshots/zip", headers=headers,
                             files={"file": ("slow.zip", data.getvalue(), "application/zip")})
        assert upload.status_code == 201
        response = client.post("/v1/jobs", headers=headers,
                               json={"snapshot_id": upload.json()["snapshot_id"], "mode": "test"})
        assert response.status_code == 202
        job_id = response.json()["job_id"]
        deadline = time.time() + 5
        while time.time() < deadline:
            status = client.get(f"/v1/jobs/{job_id}", headers=headers).json()
            if status["state"] == "running":
                break
            time.sleep(0.05)
        cancellation = client.post(f"/v1/jobs/{job_id}/cancel", headers=headers)
        assert cancellation.status_code == 200
        deadline = time.time() + 5
        while time.time() < deadline:
            status = client.get(f"/v1/jobs/{job_id}", headers=headers).json()
            if status["state"] == "cancelled":
                break
            time.sleep(0.05)
        assert status["state"] == "cancelled"
