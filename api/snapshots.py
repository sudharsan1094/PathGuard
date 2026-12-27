from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import tempfile
import uuid
import zipfile
from pathlib import Path, PurePosixPath

from core.config import Settings, get_settings
from core.paths import check_relative

_EXCLUDED_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", ".pytest_cache",
                  ".mypy_cache", ".ruff_cache", ".tox", ".nox", "dist", "build", ".ssh",
                  ".aws", ".azure", ".gnupg"}
_SECRET_NAMES = {".env", ".env.local", ".env.production", ".netrc", ".npmrc", ".pypirc",
                 "id_rsa", "id_ed25519", "credentials", "secrets.json", "service-account.json"}
_DEVICE = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
           *(f"lpt{i}" for i in range(1, 10))}


class SnapshotError(ValueError):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code


def snapshot_digest(repo: Path) -> str:
    tree_hash = hashlib.sha256()
    for path in sorted(repo.rglob("*"), key=lambda item: item.relative_to(repo).as_posix()):
        if path.is_symlink():
            raise SnapshotError("snapshot_modified", "Snapshot contains a link and is not safe to execute.")
        if path.is_file():
            relative = path.relative_to(repo).as_posix()
            tree_hash.update(relative.encode("utf-8") + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return tree_hash.hexdigest()


def validate_snapshot(snapshot: dict, settings: Settings) -> bool:
    repo = Path(snapshot.get("path", "")).resolve()
    allowed = settings.snapshot_root.resolve()
    if not repo.is_relative_to(allowed) or repo == allowed or not repo.is_dir():
        return False
    try:
        return snapshot_digest(repo) == snapshot.get("digest")
    except (OSError, SnapshotError):
        return False


def _excluded(path: PurePosixPath) -> str | None:
    if any(p.lower() in _EXCLUDED_DIRS for p in path.parts):
        return "generated_or_vcs"
    if any(p.lower() in _SECRET_NAMES or p.lower().startswith(".env.") for p in path.parts):
        return "credentials"
    if path.suffix.lower() in {".pem", ".key", ".p12", ".pfx"}:
        return "private_keys"
    return None


def _validate_member(name: str) -> PurePosixPath:
    if "\\" in name or "\x00" in name or ":" in name:
        raise SnapshotError("invalid_archive", "Archive contains an invalid path.")
    rel = PurePosixPath(name)
    if not name.strip() or any(ord(char) < 32 for char in name) or rel.is_absolute() or name.startswith("/") or ".." in rel.parts \
            or any(part in {"", "."} for part in rel.parts) or len(name) > 4_096:
        raise SnapshotError("invalid_archive", "Archive contains an invalid path.")
    if any(part.rstrip(" .").split(".")[0].lower() in _DEVICE for part in rel.parts):
        raise SnapshotError("invalid_archive", "Archive contains a reserved Windows path.")
    if any(part != part.rstrip(" .") for part in rel.parts):
        raise SnapshotError("invalid_archive", "Archive contains a Windows-ambiguous path.")
    if len(name) > 240:
        raise SnapshotError("invalid_archive", "Archive path exceeds the supported length.")
    return rel


def import_zip(data: bytes, settings: Settings | None = None, *, subdirectory: str | None = None,
               source: dict | None = None) -> dict:
    settings = settings or get_settings()
    if len(data) > settings.api_max_upload_bytes:
        raise SnapshotError("upload_too_large", "ZIP exceeds the configured upload limit.")
    try:
        archive = zipfile.ZipFile(__import__("io").BytesIO(data))
    except (zipfile.BadZipFile, OSError):
        raise SnapshotError("invalid_archive", "Upload is not a valid ZIP archive.") from None
    infos = archive.infolist()
    if len(infos) > 5_000:
        raise SnapshotError("invalid_archive", "ZIP contains too many entries.")
    seen: set[str] = set()
    total = 0
    files: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
    for info in infos:
        raw = info.filename[:-1] if info.is_dir() and info.filename.endswith("/") else info.filename
        if not raw:
            continue
        rel = _validate_member(raw)
        key = rel.as_posix().casefold()
        if key in seen:
            raise SnapshotError("invalid_archive", "ZIP contains duplicate or case-colliding paths.")
        seen.add(key)
        mode = (info.external_attr >> 16) & 0xFFFF
        file_type = stat.S_IFMT(mode)
        if (info.flag_bits & 1 or file_type not in {0, stat.S_IFREG, stat.S_IFDIR}
                or (file_type == stat.S_IFDIR and not info.is_dir())
                or (file_type == stat.S_IFREG and info.is_dir())):
            raise SnapshotError("invalid_archive", "ZIP contains encrypted or non-regular entries.")
        total += info.file_size
        if total > 80 * 1024 * 1024:
            raise SnapshotError("invalid_archive", "Expanded ZIP exceeds the configured limit.")
        if info.file_size > 0 and info.file_size / max(1, info.compress_size) > 200:
            raise SnapshotError("invalid_archive", "ZIP expansion ratio is too large.")
        if not info.is_dir():
            files.append((info, rel))
    wrapper = None
    if files:
        roots = {path.parts[0] for _, path in files}
        if len(roots) == 1 and all(len(path.parts) > 1 for _, path in files):
            wrapper = next(iter(roots))
    selected = check_relative(subdirectory).parts if subdirectory else ()
    materialized: dict[str, bytes] = {}
    excluded: set[str] = set()
    for info, rel in files:
        parts = rel.parts[1:] if wrapper else rel.parts
        if selected:
            if tuple(parts[:len(selected)]) != tuple(selected):
                continue
            parts = parts[len(selected):]
        if not parts:
            continue
        clean = PurePosixPath(*parts)
        category = _excluded(clean)
        if category:
            excluded.add(category)
            continue
        payload = archive.read(info)
        if len(payload) != info.file_size:
            raise SnapshotError("invalid_archive", "ZIP entry size did not match its metadata.")
        materialized[clean.as_posix()] = payload
    if not materialized:
        raise SnapshotError("empty_snapshot", "ZIP contains no supported project files after filtering.")
    tree_hash = hashlib.sha256()
    for name, content in sorted(materialized.items()):
        tree_hash.update(name.encode("utf-8") + b"\0" + hashlib.sha256(content).digest())
    snapshot_id = "snap_" + uuid.uuid4().hex
    settings.snapshot_root.mkdir(parents=True, exist_ok=True)
    destination = settings.snapshot_root / snapshot_id
    staging = Path(tempfile.mkdtemp(prefix=".import-", dir=settings.snapshot_root))
    try:
        for name, content in materialized.items():
            target = staging / "repo" / Path(*PurePosixPath(name).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        manifest = {"snapshot_id": snapshot_id, "digest": tree_hash.hexdigest(),
                    "source": source or {"kind": "zip"}, "excluded_categories": sorted(excluded),
                    "file_count": len(materialized)}
        (staging / "snapshot.json").write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
        os.replace(staging, destination)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return {**manifest, "path": str(destination / "repo")}
