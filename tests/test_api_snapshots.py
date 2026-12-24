from __future__ import annotations

import io
import zipfile

import pytest

from api.snapshots import SnapshotError, import_zip, validate_snapshot
from core.config import Settings


def archive(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return output.getvalue()


def test_zip_import_filters_secrets_and_fingerprints_snapshot(tmp_path):
    settings = Settings(snapshot_root=tmp_path / "snapshots", api_max_upload_bytes=50_000)
    result = import_zip(archive({"demo/task.py": "x=1\n", "demo/.env": "secret", "demo/.git/config": "x"}), settings)
    root = tmp_path / "snapshots" / result["snapshot_id"]
    assert (root / "repo" / "task.py").read_text() == "x=1\n"
    assert not (root / "repo" / ".env").exists()
    assert set(result["excluded_categories"]) == {"credentials", "generated_or_vcs"}
    assert len(result["digest"]) == 64


@pytest.mark.parametrize("name", ["../escape.py", "C:/outside.py", "tests\\..\\bad.py", "NUL.txt", "secret:stream"])
def test_zip_import_rejects_unsafe_paths(tmp_path, name):
    with pytest.raises(SnapshotError):
        import_zip(archive({name: "bad"}), Settings(snapshot_root=tmp_path / "snapshots"))


def test_zip_import_rejects_case_collisions_and_symlinks(tmp_path):
    with pytest.raises(SnapshotError, match="duplicate"):
        import_zip(archive({"task.py": "a", "TASK.py": "b"}), Settings(snapshot_root=tmp_path / "snapshots"))
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as zf:
        info = zipfile.ZipInfo("link.py")
        info.external_attr = (0o120777 << 16)
        zf.writestr(info, "../../outside")
    with pytest.raises(SnapshotError, match="non-regular"):
        import_zip(output.getvalue(), Settings(snapshot_root=tmp_path / "snapshots"))


def test_zip_import_rejects_empty_supported_tree(tmp_path):
    with pytest.raises(SnapshotError, match="no supported"):
        import_zip(archive({"demo/.env.local": "secret"}), Settings(snapshot_root=tmp_path / "snapshots"))


def test_snapshot_fingerprint_detects_modified_or_escaped_tree(tmp_path):
    settings = Settings(snapshot_root=tmp_path / "snapshots")
    value = import_zip(archive({"task.py": "value = 1\n"}), settings)
    assert validate_snapshot(value, settings)
    (tmp_path / "snapshots" / value["snapshot_id"] / "repo" / "task.py").write_text("value = 2\n")
    assert not validate_snapshot(value, settings)
