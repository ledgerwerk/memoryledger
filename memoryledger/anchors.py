from __future__ import annotations

import ast
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .errors import MemoryledgerError
from .guardrails import confined_path
from .models import MemoryAnchor

AnchorStatus = Literal["active", "stale", "needs_review"]


@dataclass(frozen=True)
class AnchorCheck:
    status: AnchorStatus
    reason: str
    line_start: int | None = None
    line_end: int | None = None


def create_path_anchor(root: Path, path: str) -> MemoryAnchor:
    """Create a repository-relative anchor that tracks path existence only."""
    target = confined_path(
        root,
        path,
        code="INVALID_ANCHOR_PATH",
        label="anchor path",
        must_exist=True,
    )
    return MemoryAnchor(
        kind="path",
        path=target.relative_to(root.resolve()).as_posix(),
    )


def check_path_anchor(root: Path, anchor: MemoryAnchor) -> AnchorCheck:
    """Check that an anchored path remains present without hashing its contents."""
    if anchor.kind != "path":
        raise MemoryledgerError(
            "INVALID_ANCHOR_KIND", f"Expected a path anchor, got {anchor.kind!r}"
        )
    try:
        target = confined_path(
            root,
            anchor.path,
            code="INVALID_ANCHOR_PATH",
            label="anchor path",
        )
    except MemoryledgerError as exc:
        return AnchorCheck("stale", str(exc))
    if not target.exists():
        return AnchorCheck("stale", f"anchored path no longer exists: {anchor.path}")
    return AnchorCheck("active", f"anchored path exists: {anchor.path}")


def _normalize_excerpt(text: str) -> str:
    return " ".join(text.split())


def _normalized_text_with_lines(text: str) -> tuple[str, list[int]]:
    parts: list[str] = []
    line_numbers: list[int] = []
    for number, line in enumerate(text.splitlines(), start=1):
        normalized_line = _normalize_excerpt(line)
        if not normalized_line:
            continue
        if parts:
            parts.append(" ")
            line_numbers.append(number)
        parts.append(normalized_line)
        line_numbers.extend([number] * len(normalized_line))
    return "".join(parts), line_numbers


def _excerpt_fingerprint(excerpt: str) -> str:
    digest = hashlib.sha256(excerpt.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def create_excerpt_anchor(root: Path, path: str, excerpt: str) -> MemoryAnchor:
    """Create a normalized text anchor and capture its current line range."""
    normalized_excerpt = _normalize_excerpt(excerpt)
    if not normalized_excerpt:
        raise MemoryledgerError("EMPTY_ANCHOR_EXCERPT", "excerpt must be non-empty")
    target = confined_path(
        root,
        path,
        code="INVALID_ANCHOR_PATH",
        label="anchor path",
        must_exist=True,
    )
    if not target.is_file():
        raise MemoryledgerError("ANCHOR_NOT_FILE", f"anchor path is not a file: {path}")
    source = target.read_text(encoding="utf-8")
    normalized_source, line_numbers = _normalized_text_with_lines(source)
    position = normalized_source.find(normalized_excerpt)
    if position < 0:
        raise MemoryledgerError(
            "ANCHOR_EXCERPT_NOT_FOUND", f"excerpt was not found in {path}"
        )
    end = position + len(normalized_excerpt) - 1
    return MemoryAnchor(
        kind="excerpt",
        path=target.relative_to(root.resolve()).as_posix(),
        fingerprint=_excerpt_fingerprint(normalized_excerpt),
        excerpt=normalized_excerpt,
        line_start=line_numbers[position],
        line_end=line_numbers[end],
    )


def check_excerpt_anchor(root: Path, anchor: MemoryAnchor) -> AnchorCheck:
    """Check normalized excerpt text and return its current line range."""
    if anchor.kind != "excerpt":
        raise MemoryledgerError(
            "INVALID_ANCHOR_KIND", f"Expected an excerpt anchor, got {anchor.kind!r}"
        )
    path_result = check_path_anchor(root, MemoryAnchor(kind="path", path=anchor.path))
    if path_result.status == "stale":
        return path_result
    normalized_excerpt = _normalize_excerpt(anchor.excerpt)
    expected_fingerprint = _excerpt_fingerprint(normalized_excerpt)
    if not normalized_excerpt or anchor.fingerprint != expected_fingerprint:
        return AnchorCheck("needs_review", "excerpt anchor fingerprint is invalid")
    target = confined_path(root, anchor.path, must_exist=True)
    normalized_source, line_numbers = _normalized_text_with_lines(
        target.read_text(encoding="utf-8")
    )
    position = normalized_source.find(normalized_excerpt)
    if position < 0:
        return AnchorCheck("needs_review", "anchored excerpt changed or is missing")
    end = position + len(normalized_excerpt) - 1
    return AnchorCheck(
        "active",
        "anchored excerpt matches",
        line_start=line_numbers[position],
        line_end=line_numbers[end],
    )


def _python_definitions(tree: ast.Module) -> dict[str, ast.AST]:
    definitions: dict[str, ast.AST] = {}

    def visit_body(body: list[ast.stmt], scope: tuple[str, ...] = ()) -> None:
        for statement in body:
            if isinstance(
                statement, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
            ):
                qualified_name = ".".join((*scope, statement.name))
                definitions[qualified_name] = statement
                visit_body(statement.body, (*scope, statement.name))

    visit_body(tree.body)
    return definitions


def _module_name(path: Path) -> str:
    parts = list(path.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _symbol_node(tree: ast.Module, path: Path, symbol: str) -> ast.AST | None:
    module_name = _module_name(path)
    local_name = symbol
    if module_name and local_name.startswith(f"{module_name}."):
        local_name = local_name[len(module_name) + 1 :]
    definitions = _python_definitions(tree)
    node = definitions.get(local_name)
    if node is not None:
        return node
    matches = [
        candidate
        for name, candidate in definitions.items()
        if name.endswith(f".{local_name}")
    ]
    return matches[0] if len(matches) == 1 else None


def _python_source(root: Path, path: str) -> tuple[Path, str]:
    target = confined_path(
        root,
        path,
        code="INVALID_ANCHOR_PATH",
        label="anchor path",
        must_exist=True,
    )
    if target.suffix not in {".py", ".pyi"} or not target.is_file():
        raise MemoryledgerError(
            "ANCHOR_NOT_PYTHON", f"anchor path is not a Python source file: {path}"
        )
    return target, target.read_text(encoding="utf-8")


def _symbol_fingerprint(node: ast.AST) -> str:
    normalized = ast.dump(node, annotate_fields=True, include_attributes=False)
    return _excerpt_fingerprint(normalized)


def create_python_symbol_anchor(root: Path, path: str, symbol: str) -> MemoryAnchor:
    """Create a fingerprint for one Python function, method, or class."""
    target, source = _python_source(root, path)
    try:
        tree = ast.parse(source, filename=str(target))
    except SyntaxError as exc:
        raise MemoryledgerError("INVALID_ANCHOR_SOURCE", str(exc)) from exc
    node = _symbol_node(tree, target.relative_to(root.resolve()), symbol)
    if node is None:
        raise MemoryledgerError(
            "ANCHOR_SYMBOL_NOT_FOUND", f"Python symbol was not found: {symbol}"
        )
    return MemoryAnchor(
        kind="python_symbol",
        path=target.relative_to(root.resolve()).as_posix(),
        symbol=symbol,
        fingerprint=_symbol_fingerprint(node),
    )


def check_python_symbol_anchor(root: Path, anchor: MemoryAnchor) -> AnchorCheck:
    """Check a Python AST fingerprint without hashing unrelated file contents."""
    if anchor.kind != "python_symbol":
        raise MemoryledgerError(
            "INVALID_ANCHOR_KIND",
            f"Expected a Python symbol anchor, got {anchor.kind!r}",
        )
    path_result = check_path_anchor(root, MemoryAnchor(kind="path", path=anchor.path))
    if path_result.status == "stale":
        return path_result
    try:
        target, source = _python_source(root, anchor.path)
        tree = ast.parse(source, filename=str(target))
    except (MemoryledgerError, SyntaxError) as exc:
        return AnchorCheck("needs_review", f"Python source cannot be verified: {exc}")
    node = _symbol_node(tree, target.relative_to(root.resolve()), anchor.symbol)
    if node is None:
        return AnchorCheck("stale", f"Python symbol no longer exists: {anchor.symbol}")
    if _symbol_fingerprint(node) != anchor.fingerprint:
        return AnchorCheck("needs_review", f"Python symbol changed: {anchor.symbol}")
    return AnchorCheck("active", f"Python symbol matches: {anchor.symbol}")
