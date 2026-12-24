"""Static, bounded repository summaries; this module never imports target code."""
from __future__ import annotations

import ast
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from core.config import Settings, get_settings
from core.paths import validate_repo

_SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__", "build", "dist"}
_LANGUAGES = {".py": "python", ".js": "javascript", ".jsx": "javascript",
              ".ts": "typescript", ".tsx": "typescript", ".go": "go", ".rs": "rust",
              ".java": "java", ".c": "c", ".h": "c", ".cc": "cpp", ".cpp": "cpp",
              ".hpp": "cpp"}


@dataclass(frozen=True)
class FunctionInfo:
    module: str
    file_path: str
    name: str
    line: int
    signature: str
    parameters: tuple[tuple[str, str | None], ...]
    return_type: str | None
    is_test: bool
    has_assertion: bool = False


@dataclass(frozen=True)
class RouteInfo:
    module: str
    app_attribute: str
    method: str
    path: str
    function: str
    line: int


@dataclass(frozen=True)
class RepositorySummary:
    supported_languages: tuple[str, ...]
    file_counts_by_language: dict[str, int]
    python_files: tuple[str, ...]
    test_files: tuple[str, ...]
    functions: tuple[FunctionInfo, ...]
    classes: tuple[tuple[str, str, int], ...]
    imports: tuple[tuple[str, str, int], ...]
    fastapi_apps: tuple[tuple[str, str], ...]
    routes: tuple[RouteInfo, ...]
    dependency_manifests: tuple[str, ...]
    parse_errors: tuple[str, ...]
    limits_reached: bool

    def to_payload(self) -> dict:
        return {
            "supported_languages": list(self.supported_languages),
            "file_counts_by_language": self.file_counts_by_language,
            "python_files": list(self.python_files),
            "test_files": list(self.test_files),
            "functions": [asdict(item) for item in self.functions],
            "classes": [list(item) for item in self.classes],
            "imports": [list(item) for item in self.imports],
            "fastapi_apps": [list(item) for item in self.fastapi_apps],
            "routes": [asdict(item) for item in self.routes],
            "dependency_manifests": list(self.dependency_manifests),
            "parse_errors": list(self.parse_errors),
            "limits_reached": self.limits_reached,
        }


def analyze_repository(repo_path: str | Path, settings: Settings | None = None) -> RepositorySummary:
    """Read source as data and extract bounded Python AST facts without executing it."""
    settings = settings or get_settings()
    repo = validate_repo(repo_path, settings)
    files = []
    for path in repo.rglob("*"):
        if any(part.casefold() in _SKIP for part in path.relative_to(repo).parts):
            continue
        if path.is_symlink():
            continue
        if path.is_file():
            files.append(path)
            if len(files) > settings.max_search_files:
                break
    files.sort(key=lambda item: item.relative_to(repo).as_posix().casefold())
    counts: dict[str, int] = {}
    python_files: list[str] = []
    tests: list[str] = []
    functions: list[FunctionInfo] = []
    classes: list[tuple[str, str, int]] = []
    imports: list[tuple[str, str, int]] = []
    apps: list[tuple[str, str]] = []
    routes: list[RouteInfo] = []
    parse_errors: list[str] = []
    manifests: list[str] = []
    for path in files:
        relative = path.relative_to(repo).as_posix()
        language = _LANGUAGES.get(path.suffix.casefold())
        if language:
            counts[language] = counts.get(language, 0) + 1
        if path.name.casefold() in {"pyproject.toml", "requirements.txt", "setup.py", "poetry.lock", "uv.lock"}:
            manifests.append(relative)
        if path.suffix.casefold() != ".py":
            continue
        python_files.append(relative)
        is_test_file = path.name.startswith("test_") or path.name.endswith("_test.py")
        if is_test_file:
            tests.append(relative)
        try:
            if path.stat().st_size > settings.max_file_bytes:
                parse_errors.append(relative)
                continue
            source = path.read_text(encoding="utf-8-sig", errors="strict")
            tree = ast.parse(source, filename=relative)
        except (OSError, UnicodeError, SyntaxError, ValueError):
            parse_errors.append(relative)
            continue
        module = _module_name(relative)
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append(_function_info(module, relative, node, is_test_file))
            elif isinstance(node, ast.ClassDef):
                classes.append((relative, node.name, node.lineno))
                for member in node.body:
                    if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        functions.append(_function_info(module, relative, member, is_test_file,
                                                        class_name=node.name))
            elif isinstance(node, ast.Import):
                imports.extend((relative, alias.name, node.lineno) for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imports.append((relative, "." * node.level + (node.module or ""), node.lineno))
        app_names = {node.targets[0].id for node in ast.walk(tree)
                     if isinstance(node, ast.Assign) and len(node.targets) == 1
                     and isinstance(node.targets[0], ast.Name) and isinstance(node.value, ast.Call)
                     and _call_name(node.value.func).endswith("FastAPI")}
        apps.extend((module, name) for name in sorted(app_names))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                    continue
                method = decorator.func.attr.upper()
                if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}:
                    continue
                if not decorator.args or not isinstance(decorator.args[0], ast.Constant) \
                        or not isinstance(decorator.args[0].value, str):
                    continue
                receiver = decorator.func.value
                if isinstance(receiver, ast.Name) and receiver.id in app_names:
                    routes.append(RouteInfo(module, receiver.id, method,
                                            decorator.args[0].value, node.name, node.lineno))
    return RepositorySummary(
        supported_languages=tuple(sorted(counts)), file_counts_by_language=counts,
        python_files=tuple(python_files), test_files=tuple(tests),
        functions=tuple(functions), classes=tuple(classes), imports=tuple(imports),
        fastapi_apps=tuple(apps), routes=tuple(routes), dependency_manifests=tuple(manifests),
        parse_errors=tuple(parse_errors[:100]), limits_reached=len(files) > settings.max_search_files,
    )


def _function_info(module: str, path: str, node, is_test: bool, class_name: str | None = None):
    args = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
    params = tuple((arg.arg, ast.unparse(arg.annotation) if arg.annotation else None) for arg in args)
    rendered = ", ".join(
        (f"{arg.arg}: {ast.unparse(arg.annotation)}" if arg.annotation else arg.arg)
        for arg in args
    )
    if node.args.vararg:
        rendered += (", " if rendered else "") + "*" + node.args.vararg.arg
    if node.args.kwarg:
        rendered += (", " if rendered else "") + "**" + node.args.kwarg.arg
    result = ast.unparse(node.returns) if node.returns else None
    signature = f"{node.name}({rendered})" + (f" -> {result}" if result else "")
    qualname = f"{class_name}.{node.name}" if class_name else node.name
    has_assertion = any(isinstance(child, ast.Assert) for child in ast.walk(node))
    return FunctionInfo(module, path, qualname, node.lineno, signature, params, result,
                        is_test, has_assertion)


def _module_name(relative: str) -> str:
    path = relative[:-3].replace("/", ".")
    if path.endswith(".__init__"):
        path = path[:-9]
    return path


def _call_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _call_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""
