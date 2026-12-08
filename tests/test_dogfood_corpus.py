from __future__ import annotations

from pathlib import Path

from memoryledger.context import build_context
from memoryledger.storage import Store, load_config
from memoryledger.verify import verify_memories


def test_repository_corpus_marks_legacy_memory_stale_and_excludes_it_from_context() -> (
    None
):
    root = Path(__file__).resolve().parents[1]
    store = Store(load_config(root))
    memories = store.all_memories()
    contents = {memory.id: store.read_content(memory.id) for memory in memories}

    verification = verify_memories(root, memories)
    statuses = {memory.memory_id: memory.status for memory in verification.memories}
    assert statuses["memory-0005"] == "stale"

    context = build_context(
        root,
        memories,
        contents,
        task="Dogfood the MemoryLedger vNext product contract and freshness anchors",
        paths=["memoryledger/retrieve.py", "memoryledger/render.py"],
    )
    current_ids = {item.memory.id for item in context.items}
    warnings = {warning["id"]: warning["status"] for warning in context.warnings}
    assert "memory-0015" in current_ids
    assert "memory-0005" not in current_ids
    assert warnings["memory-0005"] == "stale"
