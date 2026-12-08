from __future__ import annotations

import json
from pathlib import Path

from memoryledger.models import Memory, MemoryRelations

from .conftest import invoke_ok


def test_verify_reports_anchor_status_without_mutating_canonical_state(
    runner, work: Path
) -> None:
    invoke_ok(runner, ["init"])

    from memoryledger.anchors import (
        create_excerpt_anchor,
        create_path_anchor,
        create_python_symbol_anchor,
    )
    from memoryledger.cli import app
    from memoryledger.models import Memory
    from memoryledger.storage import Store, load_config

    missing_source = work / "missing.md"
    missing_source.write_text("Old rationale.\n")
    missing_anchor = create_path_anchor(work, "missing.md")
    missing_source.unlink()

    excerpt_source = work / "decision.md"
    excerpt_source.write_text("Original rationale.\n")
    excerpt_anchor = create_excerpt_anchor(work, "decision.md", "Original rationale.")
    excerpt_source.write_text("Revised rationale.\n")

    symbol_source = work / "module.py"
    symbol_source.write_text("def target():\n    return 1\n")
    symbol_anchor = create_python_symbol_anchor(work, "module.py", "target")
    symbol_source.write_text("def target():\n    return 2\n")

    active_source = work / "stable.md"
    active_source.write_text("Stable path.\n")
    active_anchor = create_path_anchor(work, "stable.md")

    store = Store(load_config(work))
    for number, anchors in enumerate(
        [[missing_anchor], [excerpt_anchor], [symbol_anchor], [active_anchor]],
        start=1,
    ):
        memory = Memory(
            id=f"memory-{number:04d}",
            kind="decision",
            title=f"Claim {number}",
            status="candidate",
            priority=100,
            scope="repo",
            scope_path="",
            render_target="none",
            source="test",
            created_version=1,
            modified_version=1,
            anchors=anchors,
        )
        store.write(memory, f"Claim {number} content.", "", "Create test record.")

    canonical_root = work / ".ledger/memoryledger"
    before = {
        path.relative_to(canonical_root).as_posix(): path.read_bytes()
        for path in canonical_root.rglob("*")
        if path.is_file()
    }
    result = runner.invoke(app, ["--json", "verify"])
    assert result.exit_code == 1, result.output
    payload = json.loads(result.output)
    verification = payload["result"]
    status_by_id = {
        memory["id"]: memory["status"] for memory in verification["memories"]
    }
    assert status_by_id == {
        "memory-0001": "stale",
        "memory-0002": "needs_review",
        "memory-0003": "needs_review",
        "memory-0004": "active",
    }
    assert verification["ok"] is False
    assert len(verification["issues"]) == 3

    after = {
        path.relative_to(canonical_root).as_posix(): path.read_bytes()
        for path in canonical_root.rglob("*")
        if path.is_file()
    }
    assert after == before


def test_verify_can_select_one_memory(runner, work: Path) -> None:
    invoke_ok(runner, ["init"])
    from memoryledger.anchors import create_path_anchor
    from memoryledger.cli import app
    from memoryledger.models import Memory
    from memoryledger.storage import Store, load_config

    source = work / "known.md"
    source.write_text("Known source.\n")
    memory = Memory(
        id="memory-0001",
        kind="decision",
        title="Known claim",
        status="candidate",
        priority=100,
        scope="repo",
        scope_path="",
        render_target="none",
        source="test",
        created_version=1,
        modified_version=1,
        anchors=[create_path_anchor(work, "known.md")],
    )
    Store(load_config(work)).write(memory, "Claim content.", "", "Create test record.")

    result = runner.invoke(app, ["verify", "memory-0001", "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["result"]["checked_memories"] == 1
    assert payload["result"]["memories"][0]["id"] == "memory-0001"


def _claim(
    memory_id: str,
    *,
    validity_status: str = "active",
    relations: MemoryRelations | None = None,
) -> Memory:
    return Memory(
        id=memory_id,
        kind="decision",
        title=memory_id,
        status="accepted",
        priority=100,
        scope="repo",
        scope_path="",
        render_target="none",
        source="test",
        created_version=1,
        modified_version=1,
        validity_status=validity_status,
        relations=relations or MemoryRelations(),
    )


def test_verify_reports_active_contradictions() -> None:
    from pathlib import Path

    from memoryledger.models import MemoryRelations
    from memoryledger.verify import verify_memories

    left = _claim(
        "memory-0001",
        relations=MemoryRelations(contradicts=["memory-0002"]),
    )
    right = _claim(
        "memory-0002",
        relations=MemoryRelations(contradicts=["memory-0001"]),
    )

    result = verify_memories(Path("."), [left, right])
    data = result.to_dict()
    assert result.ok is False
    assert len(data["relations"]) == 1
    assert data["relations"][0]["relation"] == "contradicts"


def test_verify_reports_active_superseded_claim_until_marked_superseded() -> None:
    from dataclasses import replace
    from pathlib import Path

    from memoryledger.models import MemoryRelations
    from memoryledger.verify import verify_memories

    old = _claim("memory-0001")
    replacement = _claim(
        "memory-0002",
        relations=MemoryRelations(supersedes=["memory-0001"]),
    )

    unresolved = verify_memories(Path("."), [old, replacement])
    assert unresolved.to_dict()["relations"][0]["relation"] == "supersedes"

    resolved = verify_memories(
        Path("."), [replace(old, validity_status="superseded"), replacement]
    )
    assert resolved.ok is True
    assert resolved.to_dict()["relations"] == []
