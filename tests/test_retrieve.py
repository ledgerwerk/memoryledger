from __future__ import annotations

from pathlib import Path

from memoryledger.anchors import create_python_symbol_anchor
from memoryledger.models import EvidenceRef, Memory, MemoryAnchor, MemoryRelations
from memoryledger.retrieve import recall_memories, select_recall_items


def _memory(
    memory_id: str,
    title: str,
    *,
    kind: str = "lesson",
    scope: str = "repo",
    scope_path: str = "",
    validity_status: str = "active",
    anchors: list[MemoryAnchor] | None = None,
    relations: MemoryRelations | None = None,
    evidence_refs: list[EvidenceRef] | None = None,
    status: str = "accepted",
    applies_when: list[str] | None = None,
    invalidates_when: list[str] | None = None,
) -> Memory:
    return Memory(
        id=memory_id,
        kind=kind,
        title=title,
        status=status,
        priority=100,
        scope=scope,
        scope_path=scope_path,
        render_target="none",
        source="test",
        created_version=1,
        modified_version=1,
        evidence_refs=evidence_refs or [],
        validity_status=validity_status,
        anchors=anchors or [],
        relations=relations or MemoryRelations(),
        applies_when=applies_when or [],
        invalidates_when=invalidates_when or [],
    )


def test_recall_prefers_storage_evidence_to_unrelated_rendering(tmp_path: Path) -> None:
    storage_path = "memoryledger/storage.py"
    render_path = "memoryledger/render.py"
    (tmp_path / storage_path).parent.mkdir()
    (tmp_path / storage_path).write_text("# storage\n")
    (tmp_path / render_path).write_text("# render\n")
    storage = _memory(
        "memory-0001",
        "Storage migration preserves canonical project identity",
        kind="constraint",
        scope="file",
        scope_path=storage_path,
        anchors=[MemoryAnchor(kind="path", path=storage_path)],
        evidence_refs=[EvidenceRef(kind="file", title="Storage", uri=storage_path)],
    )
    rendering = _memory(
        "memory-0002",
        "Renderer formats generated agent files",
        scope="file",
        scope_path=render_path,
        anchors=[MemoryAnchor(kind="path", path=render_path)],
        evidence_refs=[EvidenceRef(kind="file", title="Rendering", uri=render_path)],
    )

    result = recall_memories(
        tmp_path,
        [rendering, storage],
        {
            storage.id: "Migration readers require canonical identity stability.",
            rendering.id: "Format rendered documents for agents.",
        },
        task="storage migration canonical project identity",
        paths=[storage_path],
    )

    assert [item.memory.id for item in result] == ["memory-0001"]
    assert result[0].score >= 100
    assert result[0].freshness == "active"


def test_recall_ties_use_memory_id_order_independent_of_input_order(
    tmp_path: Path,
) -> None:
    first = _memory("memory-0001", "Database transaction behavior")
    second = _memory("memory-0002", "Database transaction behavior")
    contents = {
        first.id: "Atomic database transaction",
        second.id: "Atomic database transaction",
    }

    forward = recall_memories(
        tmp_path, [second, first], contents, task="database transaction"
    )
    reverse = recall_memories(
        tmp_path, [first, second], contents, task="database transaction"
    )

    assert [item.memory.id for item in forward] == ["memory-0001", "memory-0002"]
    assert [item.score for item in forward] == [item.score for item in reverse]


def test_recall_matches_directory_scope_to_descendant_path(tmp_path: Path) -> None:
    scoped = _memory(
        "memory-0001",
        "Migration invariant",
        scope="directory",
        scope_path="src/ledger",
    )
    unrelated = _memory(
        "memory-0002",
        "Unrelated invariant",
        scope="directory",
        scope_path="src/docs",
    )

    result = recall_memories(
        tmp_path,
        [scoped, unrelated],
        {
            scoped.id: "Keep migration state stable.",
            unrelated.id: "Documentation details.",
        },
        paths=["src/ledger/storage.py"],
    )

    assert [item.memory.id for item in result] == ["memory-0001"]
    assert "+35 related scope path" in result[0].reasons


def test_recall_excludes_stale_and_superseded_memories(tmp_path: Path) -> None:
    (tmp_path / "current.py").write_text("# current\n")
    current = _memory(
        "memory-0002",
        "Database migration policy",
        anchors=[MemoryAnchor(kind="path", path="current.py")],
        relations=MemoryRelations(supersedes=["memory-0001"]),
    )
    old = _memory("memory-0001", "Database migration policy old")
    stale = _memory(
        "memory-0003",
        "Database migration policy stale",
        validity_status="stale",
    )
    missing_anchor = _memory(
        "memory-0004",
        "Database migration policy missing source",
        anchors=[MemoryAnchor(kind="path", path="missing.py")],
    )

    result = recall_memories(
        tmp_path,
        [old, stale, missing_anchor, current],
        {
            memory.id: "Database migration policy"
            for memory in [old, stale, missing_anchor, current]
        },
        task="database migration",
    )

    assert [item.memory.id for item in result] == ["memory-0002"]


def test_recall_penalizes_memories_without_evidence(tmp_path: Path) -> None:
    weak = _memory("memory-0001", "Database transaction policy")
    supported = _memory(
        "memory-0002",
        "Database transaction policy",
        evidence_refs=[EvidenceRef(kind="command", title="Test", uri="pytest test_db")],
    )

    result = recall_memories(
        tmp_path,
        [weak, supported],
        {
            weak.id: "Preserve database transaction behavior.",
            supported.id: "Preserve database transaction behavior.",
        },
        task="database transaction",
    )

    assert result[0].memory.id == "memory-0002"
    assert result[0].score - result[1].score == 40
    assert result[1].evidence_strength == "weak"
    assert "-40 weak/no evidence" in result[1].reasons


def test_recall_scores_exact_python_symbol(tmp_path: Path) -> None:
    source = tmp_path / "identity.py"
    source.write_text("def resolve_identity():\n    return 'shared'\n")
    memory = _memory(
        "memory-0001",
        "Shared identity helper",
        anchors=[
            create_python_symbol_anchor(tmp_path, "identity.py", "resolve_identity")
        ],
        evidence_refs=[
            EvidenceRef(kind="file", title="Identity source", uri="identity.py")
        ],
    )

    result = recall_memories(
        tmp_path,
        [memory],
        {memory.id: "Use the shared project identity helper."},
        symbols=["resolve_identity"],
    )
    unrelated = recall_memories(
        tmp_path,
        [memory],
        {memory.id: "Use the shared project identity helper."},
        symbols=["unrelated_symbol"],
    )

    assert [item.memory.id for item in result] == ["memory-0001"]
    assert "+60 exact symbol match" in result[0].reasons
    assert unrelated == []


def test_recall_renders_conditions_and_excludes_candidates_and_handoffs(
    tmp_path: Path,
) -> None:
    active = _memory(
        "memory-0001",
        "Shared migration resolver",
        applies_when=["schema-3 workspaces are supported"],
        invalidates_when=["the shared resolver is removed"],
    )
    candidate = _memory(
        "memory-0002",
        "Shared migration resolver proposal",
        status="candidate",
    )
    handoff = _memory(
        "memory-0003",
        "Shared migration resolver handoff",
        kind="handoff",
    )
    contents = {
        active.id: "Use one resolver for project paths.",
        candidate.id: "Use this proposed resolver.",
        handoff.id: "Continue the migration later.",
    }

    items = recall_memories(
        tmp_path,
        [handoff, candidate, active],
        contents,
        task="shared migration resolver",
    )
    selection = select_recall_items(items, contents, max_items=3, budget_chars=1000)

    assert [item.memory.id for item in items] == ["memory-0001"]
    assert "Applies when: schema-3 workspaces are supported" in selection.rendered_text
    assert "Invalidated when: the shared resolver is removed" in selection.rendered_text
    assert selection.used_chars == len(selection.rendered_text)
    assert selection.used_chars <= 1000
