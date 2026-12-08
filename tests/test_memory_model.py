from __future__ import annotations

from memoryledger.models import (
    ANCHOR_KINDS,
    DURABLE_KINDS,
    KINDS,
    REVIEW_STATUSES,
    VALIDITY_STATUSES,
    VNEXT_KINDS,
    Memory,
    MemoryAnchor,
    MemoryRelations,
)


def test_legacy_memory_defaults_to_active_validity() -> None:
    memory = Memory.from_dict(
        {
            "id": "memory-0001",
            "kind": "semantic",
            "title": "Legacy claim",
            "status": "accepted",
        }
    )

    assert memory.status == "accepted"
    assert memory.validity_status == "active"
    assert memory.applies_when == []
    assert memory.invalidates_when == []
    assert memory.anchors == []
    assert memory.relations == MemoryRelations()
    assert memory.verified_at == ""
    assert memory.verified_against_commit == ""


def test_vnext_memory_round_trips_validity_anchors_and_relations() -> None:
    memory = Memory.from_dict(
        {
            "id": "memory-0002",
            "kind": "decision",
            "title": "Shared project identity",
            "status": "accepted",
            "validity_status": "needs_review",
            "verified_at": "2026-12-07T12:00:00Z",
            "verified_against_commit": "abc123",
            "anchors": [
                {
                    "kind": "python_symbol",
                    "path": "memoryledger/project.py",
                    "symbol": "resolve_workspace",
                    "fingerprint": "sha256:example",
                }
            ],
            "relations": {
                "supersedes": ["memory-0001"],
                "contradicts": [],
                "refines": ["memory-0003"],
            },
        }
    )

    stored = memory.to_dict()
    restored = Memory.from_dict(stored)

    assert memory.validity_status == "needs_review"
    assert memory.anchors == [
        MemoryAnchor(
            kind="python_symbol",
            path="memoryledger/project.py",
            symbol="resolve_workspace",
            fingerprint="sha256:example",
        )
    ]
    assert memory.relations == MemoryRelations(
        supersedes=["memory-0001"],
        refines=["memory-0003"],
    )
    assert restored == memory
    assert memory.verified_at == "2026-12-07T12:00:00Z"
    assert memory.verified_against_commit == "abc123"


def test_model_vocabulary_separates_review_and_validity() -> None:
    assert set(VNEXT_KINDS) <= set(KINDS)
    assert set(VNEXT_KINDS) == {"decision", "constraint", "lesson", "handoff"}
    assert set(DURABLE_KINDS) == {"decision", "constraint", "lesson"}
    assert set(DURABLE_KINDS) <= set(VNEXT_KINDS)
    assert "handoff" in KINDS
    assert set(REVIEW_STATUSES) == {"candidate", "accepted", "rejected", "archived"}
    assert set(VALIDITY_STATUSES) == {
        "active",
        "stale",
        "needs_review",
        "superseded",
        "retracted",
    }
    assert "python_symbol" in ANCHOR_KINDS


def test_legacy_handoff_memory_remains_readable() -> None:
    memory = Memory.from_dict(
        {
            "id": "memory-0003",
            "kind": "handoff",
            "title": "Task state",
            "status": "accepted",
        }
    )

    assert memory.kind == "handoff"
