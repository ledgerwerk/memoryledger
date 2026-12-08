from __future__ import annotations

from pathlib import Path

import pytest

from memoryledger.anchors import check_path_anchor, create_path_anchor
from memoryledger.errors import MemoryledgerError
from memoryledger.models import MemoryAnchor


def test_path_anchor_reports_missing_path_as_stale(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    source = root / "docs/decision.md"
    source.parent.mkdir()
    source.write_text("The decision rationale.\n")

    anchor = create_path_anchor(root, "docs/decision.md")
    assert anchor.path == "docs/decision.md"
    assert check_path_anchor(root, anchor).status == "active"

    source.unlink()
    result = check_path_anchor(root, anchor)
    assert result.status == "stale"
    assert "no longer exists" in result.reason


def test_path_anchor_does_not_invalidate_on_content_changes(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    source = root / "module.py"
    source.write_text("first version\n")

    anchor = create_path_anchor(root, "module.py")
    source.write_text("unrelated content changed\n")

    assert check_path_anchor(root, anchor).status == "active"


@pytest.mark.parametrize("path", ["../outside", "/etc/passwd"])
def test_path_anchor_rejects_paths_outside_repository(
    tmp_path: Path, path: str
) -> None:
    root = tmp_path / "repo"
    root.mkdir()

    with pytest.raises(MemoryledgerError, match="INVALID_ANCHOR_PATH"):
        create_path_anchor(root, path)


def test_stored_path_anchor_cannot_escape_repository(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    result = check_path_anchor(root, MemoryAnchor(kind="path", path="../outside"))

    assert result.status == "stale"
    assert "INVALID_ANCHOR_PATH" in result.reason


def test_excerpt_anchor_normalizes_whitespace_and_rebinds_lines(tmp_path: Path) -> None:
    from memoryledger.anchors import check_excerpt_anchor, create_excerpt_anchor

    root = tmp_path / "repo"
    root.mkdir()
    source = root / "docs/decision.md"
    source.parent.mkdir()
    source.write_text("Title\nThe decision   rationale.\n")

    anchor = create_excerpt_anchor(root, "docs/decision.md", "The decision\nrationale.")
    assert anchor.excerpt == "The decision rationale."
    assert (anchor.line_start, anchor.line_end) == (2, 2)

    source.write_text("Title\nNew paragraph\nThe decision\n    rationale.\n")
    result = check_excerpt_anchor(root, anchor)
    assert result.status == "active"
    assert (result.line_start, result.line_end) == (3, 4)


def test_excerpt_anchor_needs_review_when_text_changes(tmp_path: Path) -> None:
    from memoryledger.anchors import check_excerpt_anchor, create_excerpt_anchor

    root = tmp_path / "repo"
    root.mkdir()
    source = root / "decision.md"
    source.write_text("The decision rationale.\n")
    anchor = create_excerpt_anchor(root, "decision.md", "The decision rationale.")
    source.write_text("The changed rationale.\n")

    result = check_excerpt_anchor(root, anchor)
    assert result.status == "needs_review"
    assert "changed or is missing" in result.reason


def test_python_symbol_anchor_ignores_unrelated_edits(tmp_path: Path) -> None:
    from memoryledger.anchors import (
        check_python_symbol_anchor,
        create_python_symbol_anchor,
    )

    root = tmp_path / "repo"
    source = root / "pkg/mod.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def target(value):\n    return value + 1\n\ndef other():\n    return 1\n"
    )
    anchor = create_python_symbol_anchor(root, "pkg/mod.py", "pkg.mod.target")

    source.write_text(
        "def target(value):\n    return value + 1\n\ndef other():\n    return 2\n"
    )
    assert check_python_symbol_anchor(root, anchor).status == "active"


def test_python_symbol_anchor_flags_changed_and_missing_symbols(
    tmp_path: Path,
) -> None:
    from memoryledger.anchors import (
        check_python_symbol_anchor,
        create_python_symbol_anchor,
    )

    root = tmp_path / "repo"
    root.mkdir()
    source = root / "module.py"
    source.write_text("def target():\n    return 1\n")
    anchor = create_python_symbol_anchor(root, "module.py", "target")

    source.write_text("def target():\n    return 2\n")
    assert check_python_symbol_anchor(root, anchor).status == "needs_review"

    source.write_text("def replacement():\n    return 2\n")
    result = check_python_symbol_anchor(root, anchor)
    assert result.status == "stale"
    assert "no longer exists" in result.reason
