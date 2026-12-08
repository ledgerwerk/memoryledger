from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from .errors import MemoryledgerError
from .handoff import Handoff
from .models import Memory
from .retrieve import RecallItem, recall_memories, select_recall_items
from .verify import verify_memories


@dataclass(frozen=True)
class ContextResult:
    task: str
    paths: tuple[str, ...]
    symbols: tuple[str, ...]
    commands: tuple[str, ...]
    workflows: tuple[str, ...]
    items: tuple[RecallItem, ...]
    warnings: tuple[dict[str, str], ...]
    markdown: str
    budget_chars: int
    used_chars: int
    truncated: bool
    explain_score: bool

    def to_dict(self, contents: Mapping[str, str]) -> dict[str, object]:
        return {
            "task": self.task,
            "paths": list(self.paths),
            "symbols": list(self.symbols),
            "commands": list(self.commands),
            "workflows": list(self.workflows),
            "count": len(self.items),
            "budget_chars": self.budget_chars,
            "used_chars": self.used_chars,
            "truncated": self.truncated,
            "explain_score": self.explain_score,
            "items": [
                {
                    **item.memory.to_dict(),
                    "content": contents.get(item.memory.id, ""),
                    "score": item.score,
                    "reasons": list(item.reasons) if self.explain_score else [],
                    "freshness": item.freshness,
                    "evidence_strength": item.evidence_strength,
                }
                for item in self.items
            ],
            "warnings": list(self.warnings),
            "markdown": self.markdown,
        }


def _freshness(root: Path, memory: Memory) -> tuple[str, str]:
    if memory.validity_status in {"stale", "needs_review"}:
        return (
            memory.validity_status,
            f"recorded validity status is {memory.validity_status}",
        )
    if memory.validity_status != "active" or not memory.anchors:
        return memory.validity_status, ""
    result = verify_memories(root, [memory])
    verification = result.memories[0]
    reason = next(
        (anchor.reason for anchor in verification.anchors if anchor.status != "active"),
        "",
    )
    return verification.status, reason


def _context_warnings(root: Path, memories: Sequence[Memory]) -> list[dict[str, str]]:
    freshness: dict[str, tuple[str, str]] = {}
    current_ids: set[str] = set()
    for memory in memories:
        if memory.status != "accepted" or memory.kind == "handoff":
            continue
        status, reason = _freshness(root, memory)
        freshness[memory.id] = (status, reason)
        if status in {"active", "unanchored"}:
            current_ids.add(memory.id)

    superseded_by: dict[str, str] = {}
    for memory in memories:
        if memory.id not in current_ids:
            continue
        for old_id in memory.relations.supersedes:
            superseded_by.setdefault(old_id, memory.id)

    warnings: list[dict[str, str]] = []
    for memory in memories:
        if memory.status != "accepted" or memory.kind == "handoff":
            continue
        status, reason = freshness.get(memory.id, (memory.validity_status, ""))
        replacement_id = superseded_by.get(memory.id)
        if memory.validity_status == "superseded" or replacement_id:
            status = "superseded"
            reason = (
                f"superseded by {replacement_id}"
                if replacement_id
                else "recorded validity status is superseded"
            )
        elif status not in {"stale", "needs_review"}:
            continue
        warnings.append(
            {
                "id": memory.id,
                "title": memory.title,
                "status": status,
                "reason": reason,
            }
        )
    return sorted(warnings, key=lambda item: item["id"])


def _warning_section(
    warnings: Sequence[dict[str, str]], capacity: int
) -> tuple[str, bool]:
    if not warnings:
        return "", False
    heading = "## Warnings (not current)"
    if len(heading) > capacity:
        return "", True
    lines = [heading]
    truncated = False
    for warning in warnings:
        detail = (
            f"- [{warning['id']}] {warning['title']} "
            f"({warning['status']}): {warning['reason']}"
        )
        if len("\n".join([*lines, detail])) <= capacity:
            lines.append(detail)
            continue
        short = f"- [{warning['id']}] {warning['title']} ({warning['status']}; details omitted)"
        if len("\n".join([*lines, short])) <= capacity:
            lines.append(short)
        truncated = True
        break
    return "\n".join(lines), truncated


def _handoff_section(handoff: Handoff, capacity: int) -> tuple[str, bool]:
    header = "# Current task handoff"
    task_line = f"Task: {handoff.task}"
    body = handoff.body.strip()
    prefix = f"{header}\n\n{task_line}"
    full = f"{prefix}\n\n{body}" if body else prefix
    if len(full) <= capacity:
        return full, False
    if capacity <= 0:
        return "", True
    if capacity < len(header):
        return header[:capacity], True
    if capacity <= len(prefix):
        return prefix[:capacity], True
    available = capacity - len(prefix) - 2
    if not body or available <= 0:
        return prefix, True
    return f"{prefix}\n\n{body[:available]}", True


def build_context(
    root: Path,
    memories: Sequence[Memory],
    contents: Mapping[str, str],
    *,
    task: str,
    paths: Sequence[str] = (),
    symbols: Sequence[str] = (),
    commands: Sequence[str] = (),
    workflows: Sequence[str] = (),
    evidence_texts: Mapping[str, str] | None = None,
    max_items: int = 10,
    budget_chars: int = 2500,
    explain_score: bool = False,
    handoff: Handoff | None = None,
) -> ContextResult:
    """Build a read-only, budgeted Markdown and structured context result."""
    if budget_chars < 0:
        raise MemoryledgerError("INVALID_BUDGET", "budget_chars cannot be negative")
    ranked = recall_memories(
        root,
        memories,
        contents,
        task=task,
        paths=paths,
        symbols=symbols,
        commands=commands,
        workflows=workflows,
        evidence_texts=evidence_texts,
    )
    warnings = _context_warnings(root, memories)

    handoff_text = ""
    handoff_truncated = False
    content_budget = budget_chars
    if handoff is not None:
        handoff_text, handoff_truncated = _handoff_section(
            handoff, max(0, budget_chars - 2)
        )
        if handoff_text:
            content_budget = max(0, budget_chars - len(handoff_text) - 2)

    heading = "# Relevant project memory"
    include_heading = len(heading) <= content_budget
    prefix_cost = len(heading) + 2 if include_heading else 0
    warning_capacity = max(0, content_budget - prefix_cost)
    warning_text, warning_truncated = _warning_section(warnings, warning_capacity)
    remaining = max(
        0,
        content_budget - prefix_cost - len(warning_text) - (2 if warning_text else 0),
    )
    selection = select_recall_items(
        ranked,
        contents,
        max_items=max_items,
        budget_chars=remaining,
        explain_score=explain_score,
    )

    parts = [handoff_text] if handoff_text else []
    if include_heading:
        parts.append(heading)
    if selection.rendered_text:
        parts.append(selection.rendered_text)
    if warning_text:
        parts.append(warning_text)
    markdown = "\n\n".join(parts)
    truncated = selection.truncated or warning_truncated or handoff_truncated
    if not include_heading and (ranked or warnings):
        truncated = True
    return ContextResult(
        task=task,
        paths=tuple(paths),
        symbols=tuple(symbols),
        commands=tuple(commands),
        workflows=tuple(workflows),
        items=selection.items,
        warnings=tuple(warnings),
        markdown=markdown,
        budget_chars=budget_chars,
        used_chars=len(markdown),
        truncated=truncated,
        explain_score=explain_score,
    )
