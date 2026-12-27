"""Persistent, secret-safe records for mini-swe-agent attempts."""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _default_root() -> Path:
    base = os.getenv("LOCALAPPDATA") or (Path.home() / ".local" / "share")
    return Path(os.getenv("PATHGUARD_ARTIFACT_DIR") or Path(base) / "PathGuard" / "agent-artifacts")


def _git_head(repository: Path) -> str | None:
    """Read the enclosing repository's HEAD without spawning Git in an MCP worker."""
    for ancestor in (repository, *repository.parents):
        marker = ancestor / ".git"
        if marker.is_dir():
            git_dir = marker
        elif marker.is_file():
            line = marker.read_text(encoding="utf-8").strip()
            if not line.startswith("gitdir:"):
                return None
            git_dir = (ancestor / line.partition(":")[2].strip()).resolve()
        else:
            continue
        head = (git_dir / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref: "):
            return head or None
        reference = head[5:]
        ref_path = git_dir.joinpath(*reference.split("/"))
        if ref_path.is_file():
            return ref_path.read_text(encoding="ascii").strip() or None
        packed_refs = git_dir / "packed-refs"
        if packed_refs.is_file():
            for entry in packed_refs.read_text(encoding="ascii").splitlines():
                fields = entry.split(" ", 1)
                if len(fields) == 2 and fields[1] == reference:
                    return fields[0]
        return None
    return None


class AttemptArtifacts:
    """Keep a manifest and exact patch files outside the repository being proposed on."""

    def __init__(self, repository: Path, *, model: str, settings=None, root: Path | None = None):
        self.repository = repository.resolve()
        self.attempt_id = f"{datetime.now().strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:12]}"
        self.root = (root or _default_root()).expanduser().resolve()
        if self.root == self.repository or self.root.is_relative_to(self.repository):
            raise ValueError("Agent artifacts must be stored outside the source repository.")
        self.directory = self.root / self.attempt_id
        self.directory.mkdir(parents=True, exist_ok=False)
        commit = _git_head(self.repository)
        self.manifest: dict[str, Any] = {
            "schema_version": 1,
            "attempt_id": self.attempt_id,
            "started_at_utc": _utc_now(),
            "repository": {
                "identifier": str(self.repository),
                "commit": commit,
                "commit_lookup_status": "ok" if commit else "unavailable",
            },
            "agent": {"name": "mini-swe-agent", "version": "2.4.6"},
            "model": {"provider": "gemini", "name": model},
            "sandbox": {
                "image": getattr(settings, "agent_docker_image", None),
                "network": "none",
                "memory_limit": getattr(settings, "agent_memory_limit", None),
                "cpu_limit": getattr(settings, "agent_cpu_limit", None),
                "pids_limit": getattr(settings, "agent_pids_limit", None),
                "credentials_forwarded": False,
            },
            "events": [],
            "candidate": {},
            "policy": None,
            "verification": None,
            "final_status": "running",
        }
        self._write_manifest()

    def event(self, name: str, state: str, **metadata: Any) -> None:
        self.manifest["events"].append({"at_utc": _utc_now(), "stage": name, "state": state, **metadata})
        self._write_manifest()

    def record_agent(self, *, exit_status: str, calls: int, cost: float, duration_seconds: float) -> None:
        self.manifest["agent"].update({
            "exit_status": exit_status,
            "model_calls": calls,
            "reported_cost_usd": cost,
            "duration_seconds": round(duration_seconds, 3),
        })
        self._write_manifest()

    def save_patch(self, patch: str, *, filename: str, kind: str) -> dict[str, Any]:
        content = patch.encode("utf-8")
        destination = self.directory / filename
        destination.write_bytes(content)
        record = {
            "kind": kind,
            "file": filename,
            "sha256": hashlib.sha256(content).hexdigest(),
            "bytes": len(content),
        }
        self.manifest["candidate"][kind] = record
        self._write_manifest()
        return record

    def record_verification(self, *, policy: dict[str, Any], verification: dict[str, Any], final_status: str) -> None:
        self.manifest["policy"] = self._redact(policy)
        self.manifest["verification"] = self._redact(verification)
        self.finish(final_status)

    def finish(self, status: str, *, error_type: str | None = None) -> None:
        self.manifest["final_status"] = status
        self.manifest["finished_at_utc"] = _utc_now()
        if error_type:
            self.manifest["error_type"] = error_type
        self._write_manifest()

    def _write_manifest(self) -> None:
        path = self.directory / "manifest.json"
        temporary = self.directory / "manifest.json.tmp"
        temporary.write_text(json.dumps(self.manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        temporary.replace(path)

    @staticmethod
    def _redact(value: Any) -> Any:
        if isinstance(value, str):
            for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
                secret = os.getenv(name)
                if secret:
                    value = value.replace(secret, "[REDACTED]")
            return value
        if isinstance(value, list):
            return [AttemptArtifacts._redact(item) for item in value]
        if isinstance(value, dict):
            return {key: AttemptArtifacts._redact(item) for key, item in value.items()}
        return value
