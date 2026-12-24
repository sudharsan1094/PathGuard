"""Tree-sitter based code chunking with bounded text fallback for malformed files."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from core.config import Settings, get_settings
from rag.models import CodeChunk, SourceFile

_DECLARATIONS = {
    "python": frozenset({"function_definition", "class_definition"}),
    "javascript": frozenset({"function_declaration", "generator_function_declaration",
                              "class_declaration", "lexical_declaration", "variable_declaration"}),
    "typescript": frozenset({"function_declaration", "generator_function_declaration",
                              "class_declaration", "abstract_class_declaration",
                              "interface_declaration", "type_alias_declaration", "enum_declaration",
                              "lexical_declaration", "variable_declaration"}),
    "tsx": frozenset({"function_declaration", "generator_function_declaration",
                       "class_declaration", "abstract_class_declaration",
                       "interface_declaration", "type_alias_declaration", "enum_declaration",
                       "lexical_declaration", "variable_declaration"}),
    "go": frozenset({"function_declaration", "method_declaration", "type_declaration",
                      "const_declaration", "var_declaration"}),
    "rust": frozenset({"function_item", "struct_item", "enum_item", "trait_item", "impl_item",
                        "type_item", "const_item", "static_item", "mod_item"}),
    "java": frozenset({"class_declaration", "interface_declaration", "enum_declaration",
                        "record_declaration", "method_declaration", "constructor_declaration"}),
    "c": frozenset({"function_definition", "struct_specifier", "enum_specifier", "type_definition"}),
    "cpp": frozenset({"function_definition", "class_specifier", "struct_specifier",
                       "enum_specifier", "namespace_definition", "template_declaration"}),
}
_WRAPPERS = frozenset({"decorated_definition", "export_statement", "template_declaration",
                       "ambient_declaration"})
_NAME_TYPES = frozenset({"identifier", "type_identifier", "property_identifier",
                         "field_identifier", "namespace_identifier", "operator_name"})


class ParserDependencyError(RuntimeError):
    """Raised when the optional parser packages have not been installed."""


@lru_cache(maxsize=None)
def _language(language: str) -> Any:
    """Load one local grammar. Grammar wheels are installed with the optional rag extra."""

    try:
        from tree_sitter import Language

        if language == "python":
            import tree_sitter_python as grammar

            capsule = grammar.language()
        elif language == "javascript":
            import tree_sitter_javascript as grammar

            capsule = grammar.language()
        elif language in {"typescript", "tsx"}:
            import tree_sitter_typescript as grammar

            capsule = grammar.language_tsx() if language == "tsx" else grammar.language_typescript()
        elif language == "go":
            import tree_sitter_go as grammar

            capsule = grammar.language()
        elif language == "rust":
            import tree_sitter_rust as grammar

            capsule = grammar.language()
        elif language == "java":
            import tree_sitter_java as grammar

            capsule = grammar.language()
        elif language == "c":
            import tree_sitter_c as grammar

            capsule = grammar.language()
        elif language == "cpp":
            import tree_sitter_cpp as grammar

            capsule = grammar.language()
        else:
            raise ValueError(f"Unsupported Tree-sitter language: {language}")
        return Language(capsule)
    except ImportError as error:
        raise ParserDependencyError(
            "Tree-sitter RAG dependencies are missing; install PathGuard with `pip install -e .[rag]`."
        ) from error


@dataclass(frozen=True, slots=True)
class _Segment:
    start_byte: int
    end_byte: int
    symbol_name: str | None


class CodeChunker:
    """Split source at syntax boundaries and cap every resulting chunk by UTF-8 bytes."""

    def __init__(self, settings: Settings | None = None, *, max_chunk_bytes: int | None = None):
        self.settings = settings or get_settings()
        self.max_chunk_bytes = (
            self.settings.max_chunk_bytes if max_chunk_bytes is None else max_chunk_bytes
        )
        if self.max_chunk_bytes < 4:
            raise ValueError("max_chunk_bytes must be at least 4 to preserve UTF-8 characters.")

    def chunk_file(self, source: SourceFile) -> tuple[CodeChunk, ...]:
        raw = source.content.encode("utf-8")
        parser_status = "tree_sitter"
        try:
            from tree_sitter import Parser

            parser = Parser(_language(source.language))
            tree = parser.parse(raw)
            if tree.root_node.has_error:
                parser_status = "malformed_fallback"
                segments = [_Segment(0, len(raw), None)]
            else:
                segments = self._syntax_segments(tree.root_node, raw, source.language)
        except ParserDependencyError:
            raise
        except Exception:  # noqa: BLE001 - hostile or unsupported syntax must not abort indexing
            parser_status = "parser_fallback"
            segments = [_Segment(0, len(raw), None)]

        chunks: list[CodeChunk] = []
        for segment in segments:
            data = raw[segment.start_byte:segment.end_byte]
            if not data.strip():
                continue
            for piece, absolute_start in _split_bytes(data, self.max_chunk_bytes,
                                                       segment.start_byte):
                if not piece.strip():
                    continue
                start_line, end_line = _line_range(raw, absolute_start, absolute_start + len(piece))
                text = piece.decode("utf-8")
                content_hash = hashlib.sha256(piece).hexdigest()
                identity = "\0".join((source.repository_id, source.file_path,
                                       str(start_line), str(end_line), segment.symbol_name or "",
                                       content_hash))
                chunks.append(CodeChunk(
                    chunk_id=hashlib.sha256(identity.encode("utf-8")).hexdigest(),
                    repository_id=source.repository_id,
                    file_path=source.file_path,
                    language=source.language,
                    symbol_name=segment.symbol_name,
                    start_line=start_line,
                    end_line=end_line,
                    content=text,
                    content_hash=content_hash,
                    file_hash=source.content_hash,
                    parser_status=parser_status,
                ))
        return tuple(chunks)

    def _syntax_segments(self, root: Any, source: bytes, language: str) -> list[_Segment]:
        declarations = _DECLARATIONS[language]
        ranges: list[_Segment] = []
        for node in root.named_children:
            declaration = _find_declaration(node, declarations)
            if declaration is None:
                continue
            ranges.append(_Segment(node.start_byte, node.end_byte,
                                   _symbol_name(declaration, source)))

        if not ranges:
            return [_Segment(0, len(source), None)]

        ranges.sort(key=lambda item: (item.start_byte, item.end_byte))
        segments: list[_Segment] = []
        cursor = 0
        for declaration in ranges:
            if declaration.start_byte < cursor:
                continue
            if declaration.start_byte > cursor:
                segments.append(_Segment(cursor, declaration.start_byte, None))
            segments.append(declaration)
            cursor = declaration.end_byte
        if cursor < len(source):
            segments.append(_Segment(cursor, len(source), None))
        return segments


def _find_declaration(node: Any, declarations: frozenset[str]) -> Any | None:
    if node.type in declarations:
        return node
    if node.type in _WRAPPERS:
        for child in node.named_children:
            found = _find_declaration(child, declarations)
            if found is not None:
                return found
    return None


def _symbol_name(node: Any, source: bytes) -> str | None:
    name = node.child_by_field_name("name")
    if name is not None:
        return source[name.start_byte:name.end_byte].decode("utf-8", errors="replace")

    # C/C++ and variable/type declarations often put the identifier under a declarator node.
    for field in ("declarator", "type", "declaration"):
        child = node.child_by_field_name(field)
        found = _first_name(child, source) if child is not None else None
        if found:
            return found
    return _first_name(node, source)


def _first_name(node: Any, source: bytes) -> str | None:
    if node is None:
        return None
    if node.type in _NAME_TYPES:
        return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")
    for child in node.named_children:
        found = _first_name(child, source)
        if found:
            return found
    return None


def _split_bytes(data: bytes, max_bytes: int, absolute_start: int) -> list[tuple[bytes, int]]:
    """Split at line boundaries where possible; long lines split on UTF-8 character edges."""

    pieces: list[tuple[bytes, int]] = []
    pending = bytearray()
    pending_start = absolute_start
    offset = 0

    def flush() -> None:
        nonlocal pending
        if pending:
            pieces.append((bytes(pending), pending_start))
            pending = bytearray()

    for line in data.splitlines(keepends=True):
        if len(line) > max_bytes:
            flush()
            text = line.decode("utf-8")
            part = bytearray()
            part_start = absolute_start + offset
            for character in text:
                encoded = character.encode("utf-8")
                if part and len(part) + len(encoded) > max_bytes:
                    pieces.append((bytes(part), part_start))
                    part_start += len(part)
                    part = bytearray()
                part.extend(encoded)
            if part:
                pieces.append((bytes(part), part_start))
        else:
            if pending and len(pending) + len(line) > max_bytes:
                flush()
            if not pending:
                pending_start = absolute_start + offset
            pending.extend(line)
        offset += len(line)

    if offset < len(data):
        remainder = data[offset:]
        for piece, relative in _split_bytes(remainder, max_bytes, absolute_start + offset):
            pieces.append((piece, relative))
    flush()
    return pieces


def _line_range(source: bytes, start: int, end: int) -> tuple[int, int]:
    start_line = source[:start].count(b"\n") + 1
    end_line = source[:end].count(b"\n")
    if end > start and not source[start:end].endswith(b"\n"):
        end_line += 1
    return start_line, max(start_line, end_line)
