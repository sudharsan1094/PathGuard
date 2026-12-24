from __future__ import annotations

from core.config import Settings
from api.repository_analysis import analyze_repository


def test_repository_analysis_extracts_structure_without_importing_code(tmp_path):
    root = tmp_path / "targets"
    repo = root / "sample"
    repo.mkdir(parents=True)
    (repo / "app.py").write_text(
        "from fastapi import FastAPI\napp = FastAPI()\n"
        "@app.get('/health')\ndef health() -> dict[str, str]: return {'ok': 'yes'}\n"
        "class Worker:\n    def run(self, count: int) -> int: return count\n"
        "raise RuntimeError('This source must never execute during inspection')\n",
        encoding="utf-8")
    (repo / "test_app.py").write_text("def test_health(): assert True\n", encoding="utf-8")
    (repo / "pyproject.toml").write_text("[project]\nname='sample'\n", encoding="utf-8")
    summary = analyze_repository(repo, Settings(target_repos=root))
    assert summary.supported_languages == ("python",)
    assert summary.test_files == ("test_app.py",)
    assert any(item.name == "health" and item.return_type == "dict[str, str]"
               for item in summary.functions)
    assert any(item.name == "Worker.run" and item.signature == "run(self, count: int) -> int"
               for item in summary.functions)
    assert summary.fastapi_apps == (("app", "app"),)
    assert [(route.method, route.path) for route in summary.routes] == [("GET", "/health")]
    assert summary.dependency_manifests == ("pyproject.toml",)


def test_repository_analysis_classifies_unsupported_language(tmp_path):
    root = tmp_path / "targets"
    repo = root / "go_only"
    repo.mkdir(parents=True)
    (repo / "main.go").write_text("package main\nfunc main() {}\n", encoding="utf-8")
    summary = analyze_repository(repo, Settings(target_repos=root))
    assert summary.supported_languages == ("go",)
    assert summary.python_files == ()
