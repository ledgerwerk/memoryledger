from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Protocol

from ..errors import MemoryledgerError
from ..models import RunEvent, event_id_for_sequence

SESSION_V1_SCHEMA = "memoryledger.session.v1"
MAX_SESSION_JSON_BYTES = 4_000_000
ENTRY_KINDS = {
    "user_message": ("user_message", "user"),
    "assistant_summary": ("assistant_summary", "assistant"),
    "tool_call": ("tool_call", "assistant"),
    "tool_result": ("tool_result", "tool"),
    "command": ("command", "tool"),
    "command_outcome": ("command", "tool"),
    "test_result": ("test_result", "tool"),
    "file_change": ("file_change", "tool"),
    "correction": ("correction", "user"),
    "memory_correction": ("correction", "user"),
    "other": ("other", "unknown"),
}


@dataclass(frozen=True)
class DecodedRun:
    source: str
    source_session_id: str
    events: list[RunEvent]
    started_at: str = ""
    ended_at: str = ""
    visibility: str = "visible"
    source_types: dict[str, str] = field(default_factory=dict)
    source_format: str = ""


class SessionAdapter(Protocol):
    name: str

    def detect(self, payload: bytes) -> bool: ...

    def decode(self, payload: bytes) -> DecodedRun: ...


class MemoryLedgerSessionV1Adapter:
    name = "memoryledger-session-v1"

    def detect(self, payload: bytes) -> bool:
        if len(payload) > MAX_SESSION_JSON_BYTES:
            return False
        try:
            data = json.loads(payload)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return False
        return isinstance(data, dict) and data.get("schema") == SESSION_V1_SCHEMA

    def decode(self, payload: bytes) -> DecodedRun:
        if len(payload) > MAX_SESSION_JSON_BYTES:
            raise MemoryledgerError("RUN_TOO_LARGE", "session JSON exceeds size limit")
        try:
            data = json.loads(payload)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise MemoryledgerError(
                "INVALID_SESSION_PAYLOAD", "invalid session JSON"
            ) from exc
        if not isinstance(data, dict) or data.get("schema") != SESSION_V1_SCHEMA:
            raise MemoryledgerError(
                "UNSUPPORTED_SESSION_SCHEMA", "unsupported session schema"
            )

        session = data.get("session", {})
        if not isinstance(session, dict):
            raise MemoryledgerError(
                "INVALID_SESSION_PAYLOAD", "session metadata must be an object"
            )
        entries = data.get("entries")
        if not isinstance(entries, list):
            raise MemoryledgerError("INVALID_SESSION_PAYLOAD", "entries must be a list")

        source_types: dict[str, str] = {}
        events: list[RunEvent] = []
        for raw in entries:
            if not isinstance(raw, dict):
                continue
            entry_type = raw.get("type")
            mapping = (
                ENTRY_KINDS.get(entry_type) if isinstance(entry_type, str) else None
            )
            if mapping is None:
                continue
            if raw.get("visible") is False or str(
                raw.get("visibility", "")
            ).lower() in {
                "hidden",
                "private",
                "reasoning",
            }:
                continue

            source_event_id = raw.get("id")
            text = raw.get("text", "")
            if source_event_id is None or not str(source_event_id).strip():
                raise MemoryledgerError(
                    "INVALID_SESSION_PAYLOAD", "visible entries require an id"
                )
            if not isinstance(text, str):
                raise MemoryledgerError(
                    "INVALID_SESSION_PAYLOAD", "entry text must be a string"
                )

            kind, default_role = mapping
            role = raw.get("role")
            tool = raw.get("tool", "")
            outcome = raw.get("outcome", "")
            paths = raw.get("paths", [])
            if not isinstance(paths, list):
                paths = []
            events.append(
                RunEvent(
                    id=event_id_for_sequence(len(events) + 1),
                    kind=kind,
                    source_event_id=str(source_event_id),
                    timestamp=self._string(raw.get("timestamp")),
                    role=role if isinstance(role, str) else default_role,
                    text=text,
                    tool=tool if isinstance(tool, str) else "",
                    outcome=outcome if isinstance(outcome, str) else "",
                    paths=[path for path in paths if isinstance(path, str)],
                )
            )
            source_types[events[-1].id] = str(entry_type)

        source = self._string(session.get("source")) or self.name
        return DecodedRun(
            source=source,
            source_session_id=self._string(session.get("id")),
            events=events,
            started_at=self._string(session.get("started_at")),
            ended_at=self._string(session.get("ended_at")),
            visibility=self._string(session.get("visibility")) or "visible",
            source_types=source_types,
            source_format=SESSION_V1_SCHEMA,
        )

    @staticmethod
    def _string(value: object) -> str:
        return value if isinstance(value, str) else ""
