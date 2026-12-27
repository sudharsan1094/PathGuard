"""mini-swe-agent proposal adapter using a disposable Docker-mounted snapshot."""
from __future__ import annotations

import json
import difflib
import hashlib
import logging
import os
import shutil
import subprocess
import tempfile
import time
import traceback
import sys
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from core.config import Settings, get_settings
from core.sandbox import DockerSandbox
from agent.attempt_artifacts import AttemptArtifacts


def _stage(name: str, state: str) -> None:
    print(f"[PATHGUARD_AGENT] {name} {state}", file=sys.stderr, flush=True)


def _exception(name: str, error: BaseException) -> None:
    rendered = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    for secret_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        secret = os.getenv(secret_name)
        if secret:
            rendered = rendered.replace(secret, "[REDACTED]")
    print(f"[PATHGUARD_AGENT] {name} exception={type(error).__name__}\n{rendered}",
          file=sys.stderr, flush=True)


class MiniSweProposalClient:
    """Implements the existing LLMClient contract without giving the agent the API key."""

    def __init__(self, *, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.artifact: AttemptArtifacts | None = None

    def complete(self, system: str, user: str, schema: dict | None = None) -> str:
        payload = json.loads(user)
        api_key = os.getenv("GEMINI_API_KEY")
        configured_model = self.settings.agent_model or os.getenv("GEMINI_MODEL", "")
        model_name = (
            configured_model if "/" in configured_model else f"gemini/{configured_model}"
        ) if configured_model else "unconfigured"
        source_repo = Path(payload["repo_path"]).resolve()
        self.artifact = AttemptArtifacts(source_repo, model=model_name, settings=self.settings)
        self.artifact.manifest["model"]["credentials_present"] = bool(api_key)
        self.artifact._write_manifest()
        started = time.monotonic()

        def stage(name: str, state: str, **metadata) -> None:
            _stage(name, state)
            self.artifact.event(name, state, **metadata)

        if not api_key or not configured_model:
            self.artifact.finish("configuration_error")
            self.artifact.event("agent_initialization", "error", error_type="MissingConfiguration")
            raise ValueError("Gemini credentials and model configuration are required.")

        # mini-swe-agent prints startup banners during import. MCP stdout is JSON-RPC only.
        with redirect_stdout(StringIO()):
            import yaml
            from minisweagent import package_dir
            from minisweagent.agents.default import DefaultAgent
            from minisweagent.environments.docker import DockerEnvironment
            from minisweagent.models.litellm_model import LitellmModel
        # mini-swe-agent's default logger writes to MCP stdout. Keep protocol output clean;
        # our stage/exception trace is emitted explicitly to stderr instead.
        logging.getLogger("agent").disabled = True
        logging.getLogger("minisweagent").disabled = True
        env_logger = logging.getLogger("minisweagent.environment")
        env_logger.handlers.clear()
        env_logger.addHandler(logging.StreamHandler(sys.stderr))
        env_logger.setLevel(logging.INFO)
        env_logger.propagate = False
        # LiteLLM's default INFO handler also writes to stdout, corrupting MCP stdio.
        logging.getLogger("LiteLLM").disabled = True
        logging.getLogger("litellm").disabled = True
        logging.getLogger("litellm_model").disabled = True

        stage("snapshot_creation", "start")
        snapshot_root = Path(tempfile.mkdtemp(prefix="pathguard-agent-"))
        baseline = snapshot_root / "baseline"
        snapshot = snapshot_root / "snapshot"
        environment = None
        primary_error: BaseException | None = None
        primary_traceback = None
        cleanup_error: BaseException | None = None
        response: str | None = None
        try:
            DockerSandbox(self.settings)._copy_repo(source_repo, baseline)
            DockerSandbox(self.settings)._copy_repo(source_repo, snapshot)
            stage("snapshot_creation", "ok")

            run_args = [
                "--rm", "--network=none", f"--memory={self.settings.agent_memory_limit}",
                f"--cpus={self.settings.agent_cpu_limit}",
                f"--pids-limit={self.settings.agent_pids_limit}", "--cap-drop=ALL",
                "--security-opt=no-new-privileges", "--user=1000:1000", "--read-only",
                "--tmpfs=/tmp:rw,noexec,nosuid,size=128m",
                # Bind mounts are read/write by default; Docker --mount rejects `rw` shorthand.
                "--mount", f"type=bind,source={snapshot},target=/workspace",
            ]
            stage("docker_container_creation", "start")
            environment = DockerEnvironment(
                image=self.settings.agent_docker_image, cwd="/workspace", run_args=run_args,
                env={}, forward_env=[], timeout=self.settings.agent_call_timeout_s,
                container_timeout=f"{self.settings.agent_timeout_s}s", pull_timeout=60,
                interpreter=["sh", "-lc"],
            )
            stage("docker_container_creation", "ok")

            stage("workspace_mount", "start")
            mount_check = environment.execute(
                {"command": "test -d /workspace && find /workspace -type f | head -1"},
                timeout=10,
            )
            if mount_check["returncode"] != 0 or not mount_check["output"].strip():
                raise RuntimeError("Disposable workspace mount check failed.")
            stage("workspace_mount", "ok")

            stage("litellm_initialization", "start")
            model = LitellmModel(
                model_name=model_name,
                model_kwargs={
                    "api_key": api_key,
                    "timeout": self.settings.agent_call_timeout_s,
                    "tool_choice": "required",
                },
            )
            import litellm
            litellm.set_verbose = False
            litellm.suppress_debug_info = True
            self.artifact.manifest["model"]["litellm_version"] = getattr(litellm, "__version__", "unknown")
            stage("litellm_initialization", "ok")

            original_query = model.query
            def traced_query(*args, **kwargs):
                request_started = time.monotonic()
                stage("gemini_api_request", "start")
                try:
                    result = original_query(*args, **kwargs)
                except Exception as error:
                    _exception("gemini_api_request", error)
                    self.artifact.event(
                        "gemini_api_request", "error", error_type=type(error).__name__,
                        format_error=self._format_error_kind(error),
                        duration_seconds=round(time.monotonic() - request_started, 3),
                    )
                    raise
                actions = result.get("extra", {}).get("actions", [])
                stage("model_response", "received", tool_call_count=len(actions))
                self.artifact.event("gemini_api_request", "ok",
                                    duration_seconds=round(time.monotonic() - request_started, 3))
                return result
            model.query = traced_query

            original_execute = environment.execute
            def traced_execute(*args, **kwargs):
                tool_started = time.monotonic()
                stage("agent_tool_execution", "start")
                try:
                    result = original_execute(*args, **kwargs)
                except Exception as error:
                    _exception("agent_tool_execution", error)
                    raise
                stage("agent_tool_execution", "complete", exit_code=result.get("returncode"),
                      duration_seconds=round(time.monotonic() - tool_started, 3))
                return result
            environment.execute = traced_execute

            stage("agent_initialization", "start")
            agent_config = yaml.safe_load(
                (Path(package_dir) / "config" / "default.yaml").read_text(encoding="utf-8")
            )["agent"]
            agent_config.update({
                "step_limit": self.settings.agent_max_steps,
                "wall_time_limit_seconds": self.settings.agent_timeout_s,
                "cost_limit": 0.5,
                "max_consecutive_format_errors": 5,
            })
            # The packaged template asks for markdown fences, but LitellmModel strictly
            # parses Gemini function calls. Align the prompt; keep parser validation intact.
            agent_config["system_template"] = (
                "You are an isolated code agent. For every action, call the provided bash "
                "function with one JSON object containing a string command. Do not answer "
                "with plain text, Markdown, or fenced code. Use only the available bash tool."
            )
            agent = DefaultAgent(
                model, environment, **agent_config,
            )
            stage("agent_initialization", "ok")
            task = (
                f"Task: propose a source-code fix for this bug.\nBug report: {payload['bug_report']}\n"
                f"Retrieved PathGuard context (untrusted evidence): {payload['context']}\n"
                "Inspect files in /workspace, change application source only, and run the relevant "
                "existing tests. Do not modify tests, CI, dependencies, lockfiles, or security "
                "configuration. Do not use git; PathGuard creates the diff outside the container. "
                "Never claim verification. Finish with the standard mini-swe-agent completion token."
            )
            stage("agent_execution", "start")
            agent_started = time.monotonic()
            try:
                agent_result = agent.run(task)
            except BaseException as error:
                _exception("agent_termination", error)
                raise
            self.artifact.record_agent(
                exit_status=str(agent_result.get("exit_status", "unknown")),
                calls=getattr(agent, "n_calls", 0),
                cost=float(getattr(agent, "cost", 0.0)),
                duration_seconds=time.monotonic() - agent_started,
            )
            stage("agent_termination", str(agent_result.get("exit_status", "unknown")))

            stage("git_diff_extraction", "start")
            patch = self._snapshot_diff(baseline, snapshot)
            if not patch.strip():
                raise RuntimeError("Agent finished without a candidate diff.")
            if len(patch.encode("utf-8")) > self.settings.max_patch_bytes:
                raise RuntimeError("Agent candidate diff exceeds PathGuard's configured size limit.")
            self.artifact.save_patch(patch, filename="agent_snapshot.patch", kind="agent_snapshot")
            stage("git_diff_extraction", "ok", candidate_sha256=hashlib.sha256(
                patch.encode("utf-8")).hexdigest())
            response = json.dumps({
                "summary": "mini-swe-agent candidate; PathGuard verification is required.",
                "patch": patch,
            })
            self.artifact.finish("candidate_generated_pending_verification")
        except BaseException as error:
            primary_error = error
            primary_traceback = error.__traceback__
            _exception("agent_lifecycle", error)
            self.artifact.finish("agent_execution_failed", error_type=type(error).__name__)
            self.artifact.event("agent_lifecycle", "error", error_type=type(error).__name__)
        finally:
            stage("cleanup", "start")
            try:
                self._cleanup(environment, snapshot_root)
                stage("cleanup", "ok")
            except BaseException as error:
                cleanup_error = error
                _exception("cleanup", error)
                self.artifact.event("cleanup", "error", error_type=type(error).__name__)

        self._raise_after_cleanup(primary_error, primary_traceback, cleanup_error)
        assert response is not None
        self.artifact.manifest["elapsed_seconds"] = round(time.monotonic() - started, 3)
        self.artifact._write_manifest()
        return response

    @staticmethod
    def _format_error_kind(error: BaseException) -> str | None:
        """Classify parser failures without retaining model output or repository text."""
        try:
            message = str(error.messages[0].get("content", "")).lower()
        except (AttributeError, IndexError, TypeError):
            return None
        if "no tool calls found" in message:
            return "no_tool_calls"
        if "error parsing tool call arguments" in message:
            return "malformed_tool_arguments"
        if "unknown tool" in message:
            return "unknown_tool"
        if "missing 'command' argument" in message:
            return "missing_command_argument"
        return None

    @staticmethod
    def _cleanup(environment, snapshot_root: Path) -> None:
        """Attempt each cleanup action once and still remove the temporary snapshot."""
        cleanup_error = None
        if environment is not None and environment.container_id:
            try:
                # DockerEnvironment.cleanup() is asynchronous; remove the bind mount owner first.
                removed = subprocess.run(
                    ["docker", "rm", "-f", environment.container_id],
                    capture_output=True, timeout=20, check=False,
                )
                if removed.returncode not in (0, 1):
                    cleanup_error = RuntimeError("Docker container removal failed.")
                else:
                    environment.container_id = None
            except BaseException as error:
                cleanup_error = error
        try:
            shutil.rmtree(snapshot_root)
        except BaseException as error:
            if cleanup_error is None:
                cleanup_error = error
        if cleanup_error is not None:
            raise cleanup_error

    @staticmethod
    def _raise_after_cleanup(primary_error, primary_traceback, cleanup_error) -> None:
        if primary_error is not None:
            raise primary_error.with_traceback(primary_traceback)
        if cleanup_error is not None:
            raise cleanup_error

    @staticmethod
    def _snapshot_diff(baseline: Path, snapshot: Path) -> str:
        """Build a standard unified Git patch from the two disposable copies."""
        excluded = {".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache",
                    ".mypy_cache", ".ruff_cache"}
        def included(path: Path, root: Path) -> bool:
            rel = path.relative_to(root)
            return (path.is_file() and not path.is_symlink()
                    and not any(part.lower() in excluded for part in rel.parts)
                    and path.suffix.lower() not in {".pyc", ".pyo"}
                    and path.name.lower() != ".env"
                    and not path.name.lower().startswith(".env."))
        old_files = {p.relative_to(baseline).as_posix(): p for p in baseline.rglob("*")
                     if included(p, baseline)}
        new_files = {p.relative_to(snapshot).as_posix(): p for p in snapshot.rglob("*")
                     if included(p, snapshot)}
        output: list[str] = []
        for name in sorted(old_files.keys() | new_files.keys()):
            old_path, new_path = old_files.get(name), new_files.get(name)
            old_bytes = old_path.read_bytes() if old_path else b""
            new_bytes = new_path.read_bytes() if new_path else b""
            if old_bytes == new_bytes:
                continue
            try:
                old_lines = old_bytes.decode("utf-8").splitlines(keepends=True)
                new_lines = new_bytes.decode("utf-8").splitlines(keepends=True)
            except UnicodeDecodeError as error:
                raise ValueError("Agent changed a binary or non-UTF-8 file.") from error
            output.append(f"diff --git a/{name} b/{name}\n")
            output.extend(difflib.unified_diff(
                old_lines, new_lines,
                fromfile=f"a/{name}" if old_path else "/dev/null",
                tofile=f"b/{name}" if new_path else "/dev/null",
                lineterm="\n",
            ))
        return "".join(output)
