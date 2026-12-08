from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .anchors import (
    AnchorCheck,
    check_excerpt_anchor,
    check_path_anchor,
    check_python_symbol_anchor,
)
from .errors import MemoryledgerError
from .models import Memory, MemoryAnchor


@dataclass(frozen=True)
class AnchorVerification:
    kind: str
    path: str
    symbol: str
    status: str
    reason: str
    line_start: int | None = None
    line_end: int | None = None

    @classmethod
    def from_check(cls, anchor: MemoryAnchor, check: AnchorCheck) -> AnchorVerification:
        return cls(
            kind=anchor.kind,
            path=anchor.path,
            symbol=anchor.symbol,
            status=check.status,
            reason=check.reason,
            line_start=check.line_start or anchor.line_start,
            line_end=check.line_end or anchor.line_end,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "path": self.path,
            "symbol": self.symbol,
            "status": self.status,
            "reason": self.reason,
            "line_start": self.line_start,
            "line_end": self.line_end,
        }


@dataclass(frozen=True)
class MemoryVerification:
    memory_id: str
    title: str
    recorded_validity_status: str
    status: str
    anchors: list[AnchorVerification]

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.memory_id,
            "title": self.title,
            "recorded_validity_status": self.recorded_validity_status,
            "status": self.status,
            "anchors": [anchor.to_dict() for anchor in self.anchors],
        }


@dataclass(frozen=True)
class RelationFinding:
    relation: str
    memory_ids: tuple[str, ...]
    reason: str

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": "relation",
            "relation": self.relation,
            "memory_ids": list(self.memory_ids),
            "status": "needs_review",
            "reason": self.reason,
        }


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    checked_memories: int
    unanchored: list[dict[str, str]]
    memories: list[MemoryVerification]
    relations: list[RelationFinding]

    def to_dict(self) -> dict[str, object]:
        memory_results = [memory.to_dict() for memory in self.memories]
        issues = [
            {
                "memory_id": memory.memory_id,
                "title": memory.title,
                **anchor.to_dict(),
            }
            for memory in self.memories
            for anchor in memory.anchors
            if anchor.status != "active"
        ]
        relation_results = [relation.to_dict() for relation in self.relations]
        issues.extend(relation_results)
        return {
            "ok": self.ok,
            "checked_memories": self.checked_memories,
            "unanchored": self.unanchored,
            "memories": memory_results,
            "relations": relation_results,
            "issues": issues,
        }

    def human_output(self) -> str:
        lines = [f"{memory.memory_id}: {memory.status}" for memory in self.memories]
        for memory in self.memories:
            for anchor in memory.anchors:
                if anchor.status != "active":
                    label = anchor.symbol or anchor.path
                    lines.append(f"  {anchor.status}: {label}: {anchor.reason}")
        for relation in self.relations:
            ids = ", ".join(relation.memory_ids)
            lines.append(f"relation {relation.relation} ({ids}): {relation.reason}")
        if self.unanchored:
            ids = ", ".join(item["id"] for item in self.unanchored)
            lines.append(f"unanchored memories: {ids}")
        if not lines:
            return "No memories found to verify."
        return "\n".join(lines)


def _active_claim(memory: Memory) -> bool:
    return memory.status == "accepted" and memory.validity_status == "active"


def _relation_findings(
    memories: list[Memory], memory_id: str | None
) -> list[RelationFinding]:
    by_id = {memory.id: memory for memory in memories}
    selected_ids = {memory_id} if memory_id is not None else None
    seen: set[tuple[str, tuple[str, ...]]] = set()
    findings: list[RelationFinding] = []

    def add_finding(relation: str, ids: tuple[str, ...], reason: str) -> None:
        key = (relation, ids)
        if key in seen or (
            selected_ids is not None and not selected_ids.intersection(ids)
        ):
            return
        seen.add(key)
        findings.append(RelationFinding(relation, ids, reason))

    for source in memories:
        if not _active_claim(source):
            continue
        for target_id in source.relations.supersedes:
            target = by_id.get(target_id)
            if target is not None and _active_claim(target):
                ids = tuple(sorted((source.id, target.id)))
                add_finding(
                    "supersedes",
                    ids,
                    f"active memory {source.id} supersedes active memory {target.id}; "
                    "mark the prior claim superseded",
                )
        for target_id in source.relations.contradicts:
            target = by_id.get(target_id)
            if target is not None and _active_claim(target):
                ids = tuple(sorted((source.id, target.id)))
                add_finding(
                    "contradicts",
                    ids,
                    f"active memories {ids[0]} and {ids[1]} explicitly contradict each other",
                )
    return findings


def _check_anchor(root: Path, anchor: MemoryAnchor) -> AnchorCheck:
    if anchor.kind == "path":
        return check_path_anchor(root, anchor)
    if anchor.kind == "excerpt":
        return check_excerpt_anchor(root, anchor)
    if anchor.kind == "python_symbol":
        return check_python_symbol_anchor(root, anchor)
    return AnchorCheck("needs_review", f"unsupported anchor kind: {anchor.kind}")


def verify_memories(
    root: Path,
    memories: list[Memory],
    memory_id: str | None = None,
) -> VerificationResult:
    """Report current anchor freshness without changing canonical memory state."""
    selected = memories
    if memory_id is not None:
        selected = [memory for memory in memories if memory.id == memory_id]
        if not selected:
            raise MemoryledgerError("NOT_FOUND", f"Memory not found: {memory_id}")

    unanchored: list[dict[str, str]] = []
    results: list[MemoryVerification] = []
    for memory in selected:
        if not memory.anchors:
            unanchored.append(
                {
                    "id": memory.id,
                    "title": memory.title,
                    "validity_status": memory.validity_status,
                }
            )
            continue
        anchor_results = [
            AnchorVerification.from_check(anchor, _check_anchor(root, anchor))
            for anchor in memory.anchors
        ]
        statuses = {anchor.status for anchor in anchor_results}
        status = (
            "stale"
            if "stale" in statuses
            else "needs_review"
            if "needs_review" in statuses
            else "active"
        )
        results.append(
            MemoryVerification(
                memory_id=memory.id,
                title=memory.title,
                recorded_validity_status=memory.validity_status,
                status=status,
                anchors=anchor_results,
            )
        )

    relations = _relation_findings(memories, memory_id)
    anchors_ok = all(
        anchor.status == "active" for memory in results for anchor in memory.anchors
    )
    return VerificationResult(
        ok=anchors_ok and not relations,
        checked_memories=len(results),
        unanchored=unanchored,
        memories=results,
        relations=relations,
    )
