from __future__ import annotations

from pathlib import Path

from .conftest import invoke_ok


def test_vnext_metadata_round_trips_through_canonical_markdown(
    runner, work: Path
) -> None:
    invoke_ok(runner, ["init"])

    from memoryledger.models import Memory, MemoryAnchor, MemoryRelations
    from memoryledger.storage import Store, load_config

    memory = Memory(
        id="memory-0001",
        kind="decision",
        title="Shared project identity",
        status="candidate",
        priority=100,
        scope="repo",
        scope_path="",
        render_target="none",
        source="user_decision",
        created_version=1,
        modified_version=1,
        validity_status="needs_review",
        applies_when=["schema-3 workspace resolution is in use"],
        invalidates_when=["the workspace resolver is replaced"],
        anchors=[
            MemoryAnchor(
                kind="python_symbol",
                path="memoryledger/project.py",
                symbol="resolve_workspace",
                fingerprint="sha256:example",
            )
        ],
        relations=MemoryRelations(supersedes=["memory-0000"]),
        verified_at="2026-12-07T12:00:00Z",
        verified_against_commit="abc123",
    )
    store = Store(load_config(work))
    store.write(memory, "A durable project decision.", "", "Create fixture.")

    loaded = store.get("memory-0001")
    assert loaded == memory
    assert store.read_content("memory-0001") == "A durable project decision.\n"

    memory_file = work / ".ledger/memoryledger/data/memories/memory-0001.md"
    assert "validity_status: needs_review" in memory_file.read_text()
    assert "relations:" in memory_file.read_text()
    assert "applies_when:" in memory_file.read_text()
    assert "invalidates_when:" in memory_file.read_text()
