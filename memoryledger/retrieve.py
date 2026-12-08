from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .errors import MemoryledgerError
from .models import Memory
from .verify import verify_memories

_TOKEN_RE = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class RecallItem:
    memory: Memory
    score: int
    reasons: tuple[str, ...]
    freshness: str
    evidence_strength: str

    def to_dict(self) -> dict[str, object]:
        return {
            "memory": self.memory.to_dict(),
            "score": self.score,
            "reasons": list(self.reasons),
            "freshness": self.freshness,
            "evidence_strength": self.evidence_strength,
        }


@dataclass(frozen=True)
class RecallSelection:
    items: tuple[RecallItem, ...]
    used_chars: int
    rendered_text: str
    truncated: bool


def _terms(value: str) -> set[str]:
    return set(_TOKEN_RE.findall(value.casefold()))


def _query_path(value: str) -> str:
    path = PurePosixPath(value)
    if not value.strip() or path.is_absolute() or ".." in path.parts:
        raise MemoryledgerError(
            "INVALID_PATH", "recall paths must be repository-relative"
        )
    return path.as_posix()


def _paths_related(left: str, right: str) -> bool:
    left_parts = PurePosixPath(left).parts
    right_parts = PurePosixPath(right).parts
    return (
        left_parts[: len(right_parts)] == right_parts
        or right_parts[: len(left_parts)] == left_parts
    )


def recall_memories(
    root: Path,
    memories: Sequence[Memory],
    contents: Mapping[str, str],
    *,
    task: str = "",
    paths: Sequence[str] = (),
    symbols: Sequence[str] = (),
    commands: Sequence[str] = (),
    workflows: Sequence[str] = (),
    evidence_texts: Mapping[str, str] | None = None,
) -> list[RecallItem]:
    """Return active, relevant memories in deterministic score order."""
    normalized_paths = {_query_path(path) for path in paths}
    requested_symbols = set(symbols)
    requested_commands = {command.casefold() for command in commands}
    requested_workflows = {workflow.casefold() for workflow in workflows}
    query_terms = _terms(task)
    evidence_texts = evidence_texts or {}

    freshness_by_id: dict[str, str] = {}
    for memory in memories:
        if (
            memory.status != "accepted"
            or memory.validity_status != "active"
            or memory.kind == "handoff"
        ):
            continue
        anchor_status = "unanchored"
        if memory.anchors:
            verification = verify_memories(root, [memory])
            anchor_status = verification.memories[0].status
        freshness_by_id[memory.id] = anchor_status

    current_ids = {
        memory_id
        for memory_id, freshness in freshness_by_id.items()
        if freshness in {"active", "unanchored"}
    }
    superseded_ids = {
        target_id
        for memory in memories
        if memory.id in current_ids
        for target_id in memory.relations.supersedes
    }

    ranked: list[RecallItem] = []
    for memory in memories:
        freshness = freshness_by_id.get(memory.id)
        if (
            freshness is None
            or freshness not in {"active", "unanchored"}
            or memory.id in superseded_ids
        ):
            continue

        score = 0
        relevance = 0
        reasons: list[str] = []
        anchor_paths = {anchor.path for anchor in memory.anchors if anchor.path}
        memory_paths = anchor_paths | (
            {memory.scope_path} if memory.scope_path else set()
        )
        exact_path = bool(normalized_paths & memory_paths)
        if exact_path:
            score += 50
            relevance += 50
            reasons.append("+50 exact path match")

        if (
            not exact_path
            and normalized_paths
            and any(
                _paths_related(scope_path, requested_path)
                for scope_path in memory_paths
                for requested_path in normalized_paths
            )
        ):
            score += 35
            relevance += 35
            reasons.append("+35 related scope path")

        if requested_symbols and any(
            anchor.kind == "python_symbol" and anchor.symbol in requested_symbols
            for anchor in memory.anchors
        ):
            score += 60
            relevance += 60
            reasons.append("+60 exact symbol match")

        if (
            memory.scope == "command"
            and memory.scope_path.casefold() in requested_commands
        ) or (
            memory.scope == "workflow"
            and memory.scope_path.casefold() in requested_workflows
        ):
            score += 25
            relevance += 25
            reasons.append("+25 command/workflow match")

        memory_terms = _terms(
            " ".join(
                [
                    memory.title,
                    contents.get(memory.id, ""),
                    " ".join(memory.tags),
                    " ".join(
                        f"{item.title} {item.excerpt}" for item in memory.evidence_refs
                    ),
                ]
            )
        )
        matched_terms = sorted(query_terms & memory_terms)
        keyword_score = min(25, 25 * len(matched_terms) // max(len(query_terms), 1))
        if keyword_score:
            score += keyword_score
            relevance += keyword_score
            reasons.append(
                f"+{keyword_score} task keyword overlap ({', '.join(matched_terms)})"
            )

        if relevance == 0:
            continue
        if (memory.anchors and freshness == "active") or memory.verified_at:
            score += 15
            reasons.append("+15 verified source")
        if memory.kind in {"decision", "constraint"}:
            score += 10
            reasons.append(f"+10 type={memory.kind}")
        if memory.scope == "repo" and not memory.scope_path:
            score += 5
            reasons.append("+5 repo-global active memory")

        evidence_strength = (
            "strong"
            if memory.evidence_refs or evidence_texts.get(memory.id, "").strip()
            else "weak"
        )
        if evidence_strength == "weak":
            score -= 40
            reasons.append("-40 weak/no evidence")

        ranked.append(
            RecallItem(
                memory=memory,
                score=score,
                reasons=tuple(reasons),
                freshness=freshness,
                evidence_strength=evidence_strength,
            )
        )

    return sorted(ranked, key=lambda item: (-item.score, item.memory.id))


def _subject_key(item: RecallItem) -> str:
    title_terms = _TOKEN_RE.findall(item.memory.title.casefold())
    return " ".join(title_terms) or item.memory.title.casefold().strip()


def _render_recall_item(item: RecallItem, content: str, explain_score: bool) -> str:
    scope = item.memory.scope_path or item.memory.scope
    lines = [
        f"[{item.memory.id}] {item.memory.title}",
        f"Type: {item.memory.kind}; scope: {scope}",
    ]
    if item.memory.applies_when:
        lines.append(f"Applies when: {'; '.join(item.memory.applies_when)}")
    if item.memory.invalidates_when:
        lines.append(f"Invalidated when: {'; '.join(item.memory.invalidates_when)}")
    if explain_score:
        lines.append(f"Score: {item.score}")
        lines.extend(f"Why: {reason}" for reason in item.reasons)
    if content.strip():
        lines.append(content.rstrip())
    return "\n".join(lines)


def select_recall_items(
    items: Sequence[RecallItem],
    contents: Mapping[str, str],
    *,
    max_items: int,
    budget_chars: int,
    explain_score: bool = False,
) -> RecallSelection:
    """Deduplicate and bound ranked recall items by count and rendered chars."""
    if max_items < 0:
        raise MemoryledgerError("INVALID_MAX_ITEMS", "max_items cannot be negative")
    if budget_chars < 0:
        raise MemoryledgerError("INVALID_BUDGET", "budget_chars cannot be negative")

    unique_items: list[RecallItem] = []
    seen_subjects: set[str] = set()
    for item in items:
        subject = _subject_key(item)
        if subject not in seen_subjects:
            seen_subjects.add(subject)
            unique_items.append(item)

    selected: list[RecallItem] = []
    blocks: list[str] = []
    truncated = False
    for item in unique_items:
        if len(selected) >= max_items:
            truncated = True
            break
        block = _render_recall_item(
            item, contents.get(item.memory.id, ""), explain_score
        )
        candidate_text = "\n\n".join([*blocks, block])
        if len(candidate_text) > budget_chars:
            truncated = True
            continue
        selected.append(item)
        blocks.append(block)

    rendered_text = "\n\n".join(blocks)
    return RecallSelection(
        items=tuple(selected),
        used_chars=len(rendered_text),
        rendered_text=rendered_text,
        truncated=truncated,
    )
