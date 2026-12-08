from __future__ import annotations

from dataclasses import dataclass

from .adapters.run_html import (
    MAX_ENTRY_CHARS,
    MAX_HTML_BYTES,
    MAX_PAYLOAD_BYTES,
    SESSION_RE,
    StructuredHTMLSessionAdapter,
)
from .adapters.sessions import SESSION_V1_SCHEMA
from .errors import MemoryledgerError

__all__ = [
    "MAX_ENTRY_CHARS",
    "MAX_HTML_BYTES",
    "MAX_PAYLOAD_BYTES",
    "SESSION_RE",
    "RunProposal",
    "decode_session",
]

MAX_EXCERPT_CHARS = 1200
ALLOWED_TYPES = {"user_message", "memory_correction", "command_outcome"}
USER_PATTERNS = (
    "remember this",
    "store this",
    "store all the gained knowledge",
    "durable memory",
    "add this to agents.md",
    "build an agents.md",
    "update agents.md",
    "memoryledger",
    "run.html",
)
WORKFLOW_KEYWORDS = (
    "memoryledger",
    "agents.md",
    "render",
    "export",
    "review accept",
    "memory create",
    "manual_file",
    "manual.bak",
    "invalid_argument",
    "bad substitution",
    "modulenotfounderror",
    "fetchpypi",
    "pythonruntimedepscheck",
    "agents adopt",
)
ASSISTANT_SUMMARY_KEYWORDS = (
    "created memories",
    "created and accepted memories",
    "accepted memories",
    "rendered",
    "exported",
    "backup",
    "validation",
    "adoption",
)
RAW_TRANSCRIPT_MARKERS = (
    "total entries:",
    "assistant messages:",
    "tool result messages:",
    "<html",
    "session-data",
)


@dataclass(frozen=True)
class RunProposal:
    """A candidate proposal extracted from an agent run."""

    entry_id: str
    entry_type: str
    text: str
    kind: str
    title: str
    render_target: str = "linked_doc"
    timestamp: str = ""
    session_id: str = ""


def _normalized(text: str) -> str:
    return " ".join(text.lower().split())


def _safe_excerpt(text: str) -> str:
    cleaned = text.strip()
    if len(cleaned) > MAX_EXCERPT_CHARS:
        cleaned = cleaned[:MAX_EXCERPT_CHARS].rstrip() + "…"
    return cleaned


def _raw_transcript_like(text: str) -> bool:
    normalized = _normalized(text)
    return any(marker in normalized for marker in RAW_TRANSCRIPT_MARKERS)


def _classify(entry_type: str, text: str) -> RunProposal | None:
    if _raw_transcript_like(text):
        return None
    text = _safe_excerpt(text)
    normalized = _normalized(text)
    if entry_type == "memory_correction":
        if any(keyword in normalized for keyword in WORKFLOW_KEYWORDS):
            return RunProposal(
                "", entry_type, text, "episode", "Run memoryledger correction"
            )
        return None
    if entry_type == "user_message":
        if any(pattern in normalized for pattern in USER_PATTERNS) or (
            "memoryledger" in normalized and "agents.md" in normalized
        ):
            return RunProposal(
                "", entry_type, text, "episode", "Run durable memory request"
            )
        return None
    if entry_type == "command_outcome" and any(
        keyword in normalized for keyword in WORKFLOW_KEYWORDS
    ):
        return RunProposal(
            "", entry_type, text, "episode", "Run memoryledger command outcome"
        )
    if entry_type == "assistant_summary" and any(
        keyword in normalized for keyword in ASSISTANT_SUMMARY_KEYWORDS
    ):
        return RunProposal("", entry_type, text, "episode", "Run memoryledger summary")
    return None


def decode_session(html: str) -> list[RunProposal] | None:
    """Compatibility facade returning candidate proposals from structured run HTML."""
    payload = html.encode()
    if len(payload) > MAX_HTML_BYTES:
        raise MemoryledgerError("RUN_TOO_LARGE", "run HTML exceeds size limit")
    adapter = StructuredHTMLSessionAdapter()
    if not adapter.detect(payload):
        return None
    try:
        decoded = adapter.decode(payload)
    except MemoryledgerError as exc:
        if exc.code == "INVALID_SESSION_PAYLOAD":
            raise MemoryledgerError("INVALID_RUN_PAYLOAD", exc.message) from exc
        raise

    session_id = (
        "" if decoded.source_format == SESSION_V1_SCHEMA else decoded.source_session_id
    )
    proposals: list[RunProposal] = []
    for event in decoded.events:
        if not event.text.strip() or len(event.text.strip()) > MAX_ENTRY_CHARS:
            continue
        entry_type = decoded.source_types.get(event.id, event.kind)
        if (
            decoded.source_format == SESSION_V1_SCHEMA
            and entry_type not in ALLOWED_TYPES
        ):
            continue
        proposal = _classify(entry_type, event.text)
        if proposal is None:
            continue
        proposals.append(
            RunProposal(
                entry_id=event.source_event_id,
                entry_type=proposal.entry_type,
                text=proposal.text,
                kind=proposal.kind,
                title=proposal.title,
                render_target=proposal.render_target,
                timestamp=event.timestamp,
                session_id=session_id,
            )
        )
    return proposals
