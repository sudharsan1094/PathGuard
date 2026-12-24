from __future__ import annotations

import hashlib

from rag.chunker import CodeChunker
from rag.models import SourceFile


def source_file(content: str, *, file_path: str = "src/example.py", language: str = "python"):
    encoded = content.encode("utf-8")
    return SourceFile(
        repository_id="repo-1",
        file_path=file_path,
        language=language,
        content=content,
        content_hash=hashlib.sha256(encoded).hexdigest(),
        size_bytes=len(encoded),
    )


def test_python_symbols_and_inclusive_source_locations():
    source = source_file(
        "import math\n\n"
        "def area(radius):\n"
        "    return math.pi * radius**2\n\n"
        "class Circle:\n"
        "    def __init__(self, radius):\n"
        "        self.radius = radius\n"
    )

    chunks = CodeChunker(max_chunk_bytes=8_000).chunk_file(source)

    assert [(chunk.symbol_name, chunk.start_line, chunk.end_line) for chunk in chunks] == [
        (None, 1, 2), ("area", 3, 4), ("Circle", 6, 8),
    ]
    assert all(chunk.parser_status == "tree_sitter" for chunk in chunks)
    assert all(chunk.file_path == source.file_path and chunk.language == "python" for chunk in chunks)
    assert all(chunk.repository_id == source.repository_id for chunk in chunks)


def test_tree_sitter_chunks_typescript_symbols():
    source = source_file(
        "export interface User {\n  id: string;\n}\n\n"
        "export function findUser(id: string): User {\n  return { id };\n}\n",
        file_path="src/user.ts",
        language="typescript",
    )

    chunks = CodeChunker().chunk_file(source)

    assert [chunk.symbol_name for chunk in chunks] == ["User", "findUser"]
    assert [(chunk.start_line, chunk.end_line) for chunk in chunks] == [(1, 3), (5, 7)]


def test_malformed_source_uses_safe_line_fallback():
    source = source_file("def broken(:\n    return 'still indexed'\n")

    chunks = CodeChunker().chunk_file(source)

    assert len(chunks) == 1
    assert chunks[0].parser_status == "malformed_fallback"
    assert chunks[0].start_line == 1 and chunks[0].end_line == 2
    assert "still indexed" in chunks[0].content


def test_oversized_declaration_splits_without_exceeding_byte_limit():
    content = "def large():\n" + "    value = 'é' * 20\n" * 30 + "    return value\n"
    source = source_file(content)

    chunks = CodeChunker(max_chunk_bytes=64).chunk_file(source)

    assert len(chunks) > 1
    assert all(len(chunk.content.encode("utf-8")) <= 64 for chunk in chunks)
    assert all(chunk.symbol_name == "large" for chunk in chunks)
    assert "".join(chunk.content for chunk in chunks).rstrip("\n") == content.rstrip("\n")
    assert all(chunk.end_line >= chunk.start_line for chunk in chunks)


def test_single_long_unicode_line_splits_on_character_boundaries():
    content = "def long_line():\n    return '" + "é" * 80 + "'\n"
    source = source_file(content)

    chunks = CodeChunker(max_chunk_bytes=32).chunk_file(source)

    assert len(chunks) > 2
    assert all(len(chunk.content.encode("utf-8")) <= 32 for chunk in chunks)
    assert all(chunk.symbol_name == "long_line" for chunk in chunks)
    assert "".join(chunk.content for chunk in chunks).rstrip("\n") == content.rstrip("\n")
    assert all(chunk.start_line == 2 for chunk in chunks[1:])


def test_metadata_is_json_friendly_and_preserves_file_hash():
    source = source_file("def answer():\n    return 42\n")
    chunk = CodeChunker().chunk_file(source)[0]

    metadata = chunk.metadata()
    assert metadata["file_hash"] == source.content_hash
    assert metadata["file_path"] == "src/example.py"
    assert metadata["symbol_name"] == "answer"


def test_common_language_grammars_extract_top_level_symbols():
    samples = {
        "javascript": ("function greet() { return 'hi'; }\n", "greet"),
        "tsx": ("export function View() { return <div />; }\n", "View"),
        "go": ("package demo\nfunc Greet() string { return \"hi\" }\n", "Greet"),
        "rust": ("fn greet() -> &'static str { \"hi\" }\n", "greet"),
        "java": ("class Greeter { void greet() {} }\n", "Greeter"),
        "c": ("int add(int a, int b) { return a + b; }\n", "add"),
        "cpp": ("class Greeter {};\n", "Greeter"),
    }
    for language, (content, symbol) in samples.items():
        chunks = CodeChunker().chunk_file(source_file(
            content, file_path=f"src/sample.{language}", language=language,
        ))
        assert any(chunk.symbol_name == symbol for chunk in chunks), language
