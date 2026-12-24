from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import time
import threading
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Callable

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import ValidationError

from api.models import GitHubSnapshotRequest, JobRequest, TestPlanRequest
from api.service import execute_job, persist_artifacts
from api.snapshots import SnapshotError, import_zip, validate_snapshot
from api.store import JobStore
from core.config import Settings, get_settings


class RequestBoundary:
    def __init__(self, app, max_bytes: int):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        declared = headers.get(b"content-length")
        if declared:
            try:
                if int(declared) > self.max_bytes:
                    return await JSONResponse({"error": {"code": "request_too_large", "message": "Request exceeds configured size limit."}}, status_code=413)(scope, receive, send)
            except ValueError:
                return await JSONResponse({"error": {"code": "invalid_content_length", "message": "Content-Length is invalid."}}, status_code=400)(scope, receive, send)
        seen = 0

        async def limited_receive():
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.max_bytes:
                    raise SnapshotError("request_too_large", "Request exceeds configured size limit.")
            return message

        try:
            await self.app(scope, limited_receive, send)
        except SnapshotError as error:
            await JSONResponse({"error": {"code": error.code, "message": str(error)}}, status_code=413)(scope, receive, send)


def _github_component(value: str, name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", value) or value in {".", ".."}:
        raise HTTPException(422, detail={"code": "invalid_github_identifier", "message": f"Invalid {name}."})
    return value


def _api_request(client, url: str, *, allowed: set[str], params=None, max_redirects=4):
    for _ in range(max_redirects + 1):
        parsed_url = __import__("urllib.parse", fromlist=["urlparse"]).urlparse(url)
        host = parsed_url.hostname
        if parsed_url.scheme != "https" or host not in allowed:
            raise HTTPException(502, detail={"code": "unsafe_redirect", "message": "GitHub returned an untrusted redirect."})
        response = client.get(url, params=params, follow_redirects=False, headers={"Accept": "application/vnd.github+json"})
        params = None
        if response.status_code in {301, 302, 303, 307, 308}:
            location = response.headers.get("location")
            if not location:
                break
            url = __import__("urllib.parse", fromlist=["urljoin"]).urljoin(url, location)
            continue
        return response
    raise HTTPException(502, detail={"code": "github_redirect_limit", "message": "GitHub redirect limit was exceeded."})


def _resolve_docker_cli(path: str | None, *, windows: bool | None = None) -> str | None:
    """Resolve the executable suffix that Python subprocess needs on Windows."""
    if not path:
        return None
    if windows is None:
        windows = os.name == "nt"
    candidate = Path(path)
    if windows and not candidate.suffix:
        executable = candidate.with_suffix(".exe")
        if executable.is_file():
            return str(executable)
    return path


def create_app(settings: Settings | None = None, *, store: JobStore | None = None,
               job_executor: Callable = execute_job) -> FastAPI:
    settings = settings or get_settings()
    store = store or JobStore(settings.snapshot_root.parent / "jobs.sqlite3")
    cancel_events: dict[str, threading.Event] = {}
    pending_cancellations: set[str] = set()
    if not settings.api_token or len(settings.api_token) < 24:
        # App construction remains testable; the startup hook refuses unsafe live service.
        pass

    async def worker_loop():
        while True:
            job = await asyncio.to_thread(store.claim)
            if job is None:
                await asyncio.sleep(0.25)
                continue
            try:
                cancel_event = threading.Event()
                cancel_events[job["id"]] = cancel_event
                if job["id"] in pending_cancellations:
                    pending_cancellations.discard(job["id"])
                    cancel_event.set()
                snapshot = await asyncio.to_thread(store.get_snapshot, job["snapshot_id"])
                if not snapshot:
                    result = {"verdict": "failed", "verified": False, "reason": "Snapshot record is missing."}
                elif not validate_snapshot(snapshot, settings):
                    result = {"verdict": "snapshot_modified", "verified": False,
                              "reason": "Snapshot digest or ownership validation failed."}
                else:
                    request_obj = JobRequest.model_validate(job["request"])
                    await asyncio.to_thread(store.update, job["id"], stage="verification")
                    if job_executor is execute_job:
                        result = await asyncio.to_thread(job_executor, request_obj, snapshot, settings, cancel_event)
                    else:
                        result = await asyncio.to_thread(job_executor, request_obj, snapshot, settings)
                artifacts = await asyncio.to_thread(persist_artifacts, settings, job["id"], job["snapshot_id"],
                                                   JobRequest.model_validate(job["request"]), result, snapshot)
                result["artifacts"] = artifacts
                state = ("cancelled" if result.get("verdict") == "cancelled" else
                         "completed" if result.get("verdict") not in {"failed", "provider_unavailable", "infrastructure_error"} else "failed")
                await asyncio.to_thread(store.update, job["id"], state=state, stage="complete", result=result)
            except Exception as error:
                # User data and provider exceptions are never included in logs or API output.
                safe = {"verdict": "infrastructure_error", "verified": False,
                        "reason": f"Job execution failed ({type(error).__name__})."}
                try:
                    await asyncio.to_thread(store.update, job["id"], state="failed", stage="failed",
                                            result=safe, error_code="execution_failed")
                except Exception:
                    pass
            finally:
                cancel_events.pop(job["id"], None)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.api_host not in {"127.0.0.1", "localhost", "::1"}:
            raise RuntimeError("PathGuard API must bind to loopback.")
        if not settings.api_token or len(settings.api_token) < 24:
            raise RuntimeError("PATHGUARD_API_TOKEN must contain at least 24 characters.")
        settings.snapshot_root.mkdir(parents=True, exist_ok=True)
        settings.artifact_root.mkdir(parents=True, exist_ok=True)
        task = asyncio.create_task(worker_loop(), name="pathguard-job-worker")
        try:
            yield
        finally:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    app = FastAPI(title="PathGuard API", version="1.0.0", lifespan=lifespan)
    app.state.settings, app.state.store = settings, store
    app.add_middleware(RequestBoundary, max_bytes=settings.api_max_upload_bytes + 256 * 1024)
    if settings.api_allowed_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(settings.api_allowed_origins),
                           allow_methods=["GET", "POST", "DELETE"], allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
                           allow_credentials=False)
    bearer = HTTPBearer(auto_error=False)
    rates: dict[str, deque[float]] = {}
    rate_lock = threading.Lock()

    @app.middleware("http")
    async def host_boundary(request: Request, call_next):
        host = request.headers.get("host", "").split(":", 1)[0].strip("[]").lower()
        if host not in {"127.0.0.1", "localhost", "::1"}:
            return JSONResponse({"error": {"code": "invalid_host", "message": "Only local Host values are accepted."}}, status_code=400)
        now = time.monotonic()
        key = request.client.host if request.client else "unknown"
        with rate_lock:
            requests = rates.setdefault(key, deque())
            while requests and requests[0] < now - 60:
                requests.popleft()
            if len(requests) >= 120:
                return JSONResponse({"error": {"code": "rate_limited", "message": "Local request rate limit exceeded."}}, status_code=429)
            requests.append(now)
        return await call_next(request)

    def authorize(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if credentials is None or credentials.scheme.casefold() != "bearer" or not secrets.compare_digest(credentials.credentials, settings.api_token):
            raise HTTPException(401, detail={"code": "unauthorized", "message": "Bearer authentication is required."}, headers={"WWW-Authenticate": "Bearer"})

    @app.exception_handler(HTTPException)
    async def http_error(_request, error: HTTPException):
        detail = error.detail if isinstance(error.detail, dict) else {"code": "request_error", "message": str(error.detail)}
        return JSONResponse({"error": detail}, status_code=error.status_code, headers=error.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, error: RequestValidationError):
        fields = [{"field": ".".join(str(part) for part in item.get("loc", ()) if part != "body"),
                   "type": item.get("type", "invalid")} for item in error.errors()]
        return JSONResponse({"error": {"code": "invalid_request", "message": "Request validation failed.",
                                        "fields": fields}}, status_code=422)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/v1/capabilities", dependencies=[Depends(authorize)])
    async def capabilities():
        docker = _resolve_docker_cli(shutil.which("docker"))
        daemon = False
        image = False
        if docker:
            try:
                daemon = subprocess.run([docker, "info"], capture_output=True, timeout=4).returncode == 0
                image = daemon and subprocess.run([docker, "image", "inspect", settings.docker_image], capture_output=True, timeout=4).returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                pass
        repair_providers = []
        if settings.api_allow_remote_repair:
            if (os.getenv("GEMINI_API_KEY") and os.getenv("GEMINI_MODEL")
                    and (not settings.free_only or settings.gemini_free_confirmed)):
                repair_providers.append("gemini")
            if (os.getenv("GROQ_API_KEY") and settings.groq_free_plan_confirmed
                    and settings.groq_data_controls_confirmed):
                repair_providers.append("groq")
            if (os.getenv("GEMINI_API_KEY") and settings.agent_backend == "mini-swe-agent"
                    and (not settings.free_only or settings.gemini_free_confirmed)):
                repair_providers.append("mini-agent")
        return {"offline": True, "modes": ["test", "verify", "repair", "test-plan"],
                "planned_modes": ["existing_pytest", "hypothesis", "schemathesis"],
                "runner_profiles": ["python-pytest"], "docker_daemon": daemon, "runner_image": image,
                "repair_available": bool(repair_providers), "repair_providers": repair_providers,
                "configured_llm_provider": settings.llm_provider,
                "remote_repair_requires_admin_and_job_opt_in": True,
                "missing_prerequisites": [] if daemon and image else ["docker daemon or pathguard-runner image"]}

    @app.get("/v1/github/users/{login}/repos", dependencies=[Depends(authorize)])
    async def github_repos(login: str, page: int = 1, per_page: int = 100):
        login = _github_component(login, "login")
        if not 1 <= page <= 100 or not 1 <= per_page <= 100:
            raise HTTPException(422, detail={"code": "invalid_pagination", "message": "Pagination is out of range."})
        import httpx
        url = f"https://api.github.com/users/{login}/repos"
        try:
            with httpx.Client(timeout=10, trust_env=False) as client:
                response = _api_request(client, url, allowed={"api.github.com"}, params={"page": page, "per_page": per_page, "type": "owner"})
        except httpx.HTTPError:
            raise HTTPException(503, detail={"code": "github_unavailable", "message": "GitHub request failed."}) from None
        if response.status_code == 404:
            raise HTTPException(404, detail={"code": "repository_owner_not_found", "message": "GitHub owner was not found."})
        if response.status_code == 403 or response.status_code == 429:
            raise HTTPException(429, detail={"code": "github_rate_limited", "message": "GitHub rate limit was reached.", "retry_after": response.headers.get("Retry-After")})
        if response.status_code != 200:
            raise HTTPException(502, detail={"code": "github_error", "message": "GitHub request failed."})
        body = response.json()
        if not isinstance(body, list):
            raise HTTPException(502, detail={"code": "invalid_github_response", "message": "GitHub returned an invalid response."})
        return [{"owner": item.get("owner", {}).get("login"), "name": item.get("name"),
                 "default_branch": item.get("default_branch"), "private": item.get("private", False)} for item in body]

    @app.post("/v1/snapshots/zip", status_code=201, dependencies=[Depends(authorize)])
    async def upload_zip(file: UploadFile = File(...), subdirectory: str | None = None):
        if not file.filename or Path(file.filename).suffix.lower() != ".zip":
            raise HTTPException(415, detail={"code": "unsupported_upload", "message": "Upload one ZIP file."})
        content = await file.read(settings.api_max_upload_bytes + 1)
        if len(content) > settings.api_max_upload_bytes:
            raise HTTPException(413, detail={"code": "upload_too_large", "message": "ZIP exceeds the configured limit."})
        try:
            snapshot = await asyncio.to_thread(import_zip, content, settings, subdirectory=subdirectory)
            await asyncio.to_thread(store.save_snapshot, snapshot)
        except SnapshotError as error:
            raise HTTPException(422, detail={"code": error.code, "message": str(error)}) from None
        return {k: snapshot[k] for k in ("snapshot_id", "digest", "file_count", "excluded_categories")}

    @app.post("/v1/snapshots/github", status_code=201, dependencies=[Depends(authorize)])
    async def github_snapshot(body: GitHubSnapshotRequest):
        owner, repo = _github_component(body.owner, "owner"), _github_component(body.repo, "repository")
        ref = body.ref or "HEAD"
        if not isinstance(ref, str) or not re.fullmatch(r"[A-Za-z0-9._/-]{1,200}", ref) or ".." in ref:
            raise HTTPException(422, detail={"code": "invalid_git_ref", "message": "Git ref is invalid."})
        import httpx
        try:
            with httpx.Client(timeout=15, trust_env=False) as client:
                commit_response = _api_request(client, f"https://api.github.com/repos/{owner}/{repo}/commits/{ref}", allowed={"api.github.com"})
                if commit_response.status_code != 200:
                    raise HTTPException(502, detail={"code": "github_commit_unavailable", "message": "Could not resolve the selected Git ref."})
                commit = commit_response.json().get("sha", "")
                if not re.fullmatch(r"[0-9a-f]{40}", commit):
                    raise HTTPException(502, detail={"code": "invalid_github_response", "message": "GitHub did not return a full commit SHA."})
                archive_response = _api_request(client, f"https://codeload.github.com/{owner}/{repo}/zip/{commit}", allowed={"codeload.github.com"})
                if archive_response.status_code != 200:
                    raise HTTPException(502, detail={"code": "github_archive_unavailable", "message": "Could not download the resolved repository snapshot."})
                if len(archive_response.content) > settings.api_max_upload_bytes:
                    raise HTTPException(413, detail={"code": "repository_too_large", "message": "GitHub archive exceeds the configured size limit."})
                snapshot = await asyncio.to_thread(import_zip, archive_response.content, settings,
                    subdirectory=body.subdirectory, source={"kind": "github", "owner": owner, "repo": repo, "commit": commit})
                snapshot["commit"] = commit
                await asyncio.to_thread(store.save_snapshot, snapshot)
        except httpx.HTTPError:
            raise HTTPException(503, detail={"code": "github_unavailable", "message": "GitHub request failed."}) from None
        return {k: snapshot[k] for k in ("snapshot_id", "digest", "commit", "file_count", "excluded_categories")}

    @app.get("/v1/snapshots/{snapshot_id}", dependencies=[Depends(authorize)])
    async def inspect_snapshot(snapshot_id: str):
        snapshot = await asyncio.to_thread(store.get_snapshot, snapshot_id)
        if not snapshot:
            raise HTTPException(404, detail={"code": "snapshot_not_found", "message": "Snapshot does not exist."})
        if not await asyncio.to_thread(validate_snapshot, snapshot, settings):
            raise HTTPException(409, detail={"code": "snapshot_modified", "message": "Snapshot digest or ownership validation failed."})
        return {key: snapshot.get(key) for key in
                ("snapshot_id", "digest", "commit", "file_count", "source", "excluded_categories")}

    @app.get("/v1/snapshots/{snapshot_id}/analysis", dependencies=[Depends(authorize)])
    async def analyze_snapshot(snapshot_id: str):
        snapshot = await asyncio.to_thread(store.get_snapshot, snapshot_id)
        if not snapshot:
            raise HTTPException(404, detail={"code": "snapshot_not_found", "message": "Snapshot does not exist."})
        if not await asyncio.to_thread(validate_snapshot, snapshot, settings):
            raise HTTPException(409, detail={"code": "snapshot_modified", "message": "Snapshot digest or ownership validation failed."})
        try:
            from api.repository_analysis import analyze_repository
            summary = await asyncio.to_thread(analyze_repository, snapshot["path"], settings)
        except (OSError, ValueError):
            raise HTTPException(422, detail={"code": "analysis_unsupported", "message": "Repository analysis failed for the validated snapshot."}) from None
        return summary.to_payload()

    @app.post("/v1/snapshots/{snapshot_id}/test-plans", dependencies=[Depends(authorize)])
    async def create_test_plan(snapshot_id: str, body: TestPlanRequest):
        snapshot = await asyncio.to_thread(store.get_snapshot, snapshot_id)
        if not snapshot:
            raise HTTPException(404, detail={"code": "snapshot_not_found", "message": "Snapshot does not exist."})
        if not await asyncio.to_thread(validate_snapshot, snapshot, settings):
            raise HTTPException(409, detail={"code": "snapshot_modified", "message": "Snapshot digest or ownership validation failed."})
        try:
            from api.planner import plan_test
            from api.repository_analysis import analyze_repository
            summary = await asyncio.to_thread(analyze_repository, snapshot["path"], settings)
            plan = plan_test(summary, body)
        except (OSError, ValueError):
            raise HTTPException(422, detail={"code": "planning_failed", "message": "A safe test plan could not be produced."}) from None
        return {"snapshot_id": snapshot_id, "plan": plan.to_payload(),
                "repository": {"languages": list(summary.supported_languages),
                               "python_files": len(summary.python_files),
                               "test_files": len(summary.test_files),
                               "routes": len(summary.routes)}}

    @app.post("/v1/jobs", status_code=202, dependencies=[Depends(authorize)])
    async def submit_job(body: JobRequest, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
        snapshot = await asyncio.to_thread(store.get_snapshot, body.snapshot_id)
        if not snapshot:
            raise HTTPException(404, detail={"code": "snapshot_not_found", "message": "Snapshot does not exist."})
        payload = body.model_dump(mode="json")
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        try:
            job, created = await asyncio.to_thread(store.submit, body.snapshot_id, payload, digest,
                                                   idempotency_key, settings.api_queue_limit)
        except ValueError:
            raise HTTPException(409, detail={"code": "idempotency_conflict", "message": "Idempotency key was used with another request."}) from None
        except OverflowError:
            raise HTTPException(503, detail={"code": "queue_full", "message": "Job queue is full."}) from None
        return {"job_id": job["id"], "state": job["state"], "status_url": f"/v1/jobs/{job['id']}", "reused": not created}

    @app.get("/v1/jobs/{job_id}", dependencies=[Depends(authorize)])
    async def get_job(job_id: str):
        job = await asyncio.to_thread(store.get, job_id)
        if not job:
            raise HTTPException(404, detail={"code": "job_not_found", "message": "Job does not exist."})
        return {"job_id": job["id"], "state": job["state"], "stage": job["stage"],
                "verdict": (job["result"] or {}).get("verdict"), "verified": (job["result"] or {}).get("verified", False),
                "elapsed_ms": (job["result"] or {}).get("elapsed_ms"),
                "counts": {key: (job["result"] or {}).get(key) for key in
                           ("policy_ok", "reproduced_before", "repro_passes_after", "regression_green")},
                "reason": (job["result"] or {}).get("reason") or (job["result"] or {}).get("failure_reason"),
                "result": job["result"], "error_code": job["error_code"]}

    @app.post("/v1/jobs/{job_id}/cancel", dependencies=[Depends(authorize)])
    async def cancel_job(job_id: str):
        found, state = await asyncio.to_thread(store.cancel, job_id)
        if not found:
            raise HTTPException(404, detail={"code": "job_not_found", "message": "Job does not exist."})
        if state == "running":
            event = cancel_events.get(job_id)
            if event is None:
                pending_cancellations.add(job_id)
                return {"job_id": job_id, "state": "cancel_requested"}
            event.set()
            return {"job_id": job_id, "state": "cancel_requested"}
        return {"job_id": job_id, "state": state}

    @app.get("/v1/jobs/{job_id}/artifacts/{kind}", dependencies=[Depends(authorize)])
    async def artifact(job_id: str, kind: str):
        if kind not in {"report", "candidate_patch", "manifest"}:
            raise HTTPException(404, detail={"code": "artifact_not_found", "message": "Artifact does not exist."})
        job = await asyncio.to_thread(store.get, job_id)
        if not job or not job["result"] or kind not in job["result"].get("artifacts", {}):
            raise HTTPException(404, detail={"code": "artifact_not_found", "message": "Artifact does not exist."})
        path = settings.artifact_root / job["snapshot_id"] / job_id / job["result"]["artifacts"][kind]["name"]
        if not path.is_file() or not path.resolve().is_relative_to(settings.artifact_root):
            raise HTTPException(404, detail={"code": "artifact_not_found", "message": "Artifact does not exist."})
        return FileResponse(path, filename=path.name)

    @app.delete("/v1/snapshots/{snapshot_id}", dependencies=[Depends(authorize)])
    async def delete_snapshot(snapshot_id: str):
        snapshot = await asyncio.to_thread(store.get_snapshot, snapshot_id)
        if not snapshot:
            raise HTTPException(404, detail={"code": "snapshot_not_found", "message": "Snapshot does not exist."})
        active = any(job["snapshot_id"] == snapshot_id and job["state"] in {"queued", "running"}
                     for job in await asyncio.to_thread(_snapshot_jobs, store))
        if active:
            raise HTTPException(409, detail={"code": "snapshot_in_use", "message": "Snapshot has active jobs."})
        path = Path(snapshot["path"]).parent.resolve()
        if not path.is_relative_to(settings.snapshot_root):
            raise HTTPException(409, detail={"code": "snapshot_path_invalid", "message": "Snapshot ownership check failed."})
        shutil.rmtree(path)
        await asyncio.to_thread(store.delete_snapshot, snapshot_id)
        artifact_dir = settings.artifact_root / snapshot_id
        if artifact_dir.exists() and artifact_dir.resolve().is_relative_to(settings.artifact_root):
            shutil.rmtree(artifact_dir)
        return {"snapshot_id": snapshot_id, "deleted": True}

    return app


def _snapshot_jobs(store: JobStore):
    with store.connection() as db:
        return [dict(row) for row in db.execute("SELECT snapshot_id,state FROM jobs")]


app = create_app()
