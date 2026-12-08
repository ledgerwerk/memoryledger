from __future__ import annotations

import base64
import json
import re
from typing import Any

from ..errors import MemoryledgerError
from ..guardrails import MAX_RUN_EVENT_CHARS
from ..models import RunEvent, event_id_for_sequence
from .sessions import (
    SESSION_V1_SCHEMA,
    DecodedRun,
    MemoryLedgerSessionV1Adapter,
)

MAX_HTML_BYTES = 2_000_000
MAX_PAYLOAD_BYTES = 1_000_000
MAX_ENTRY_CHARS = MAX_RUN_EVENT_CHARS
SESSION_RE = re.compile(
    r'<script[^>]+id=["\']session-data["\'][^>]*>([^<]+)</script>',
    re.IGNORECASE,
)


class StructuredHTMLSessionAdapter:
    name = "structured-run-html"

    def detect(self, payload: bytes) -> bool:
        html = payload.decode("utf-8", errors="replace")
        return SESSION_RE.search(html) is not None

    def decode(self, payload: bytes) -> DecodedRun:
        if len(payload) > MAX_HTML_BYTES:
            raise MemoryledgerError("RUN_TOO_LARGE", "run HTML exceeds size limit")
        html = payload.decode("utf-8", errors="replace")
        match = SESSION_RE.search(html)
        if match is None:
            raise MemoryledgerError(
                "UNSUPPORTED_RUN_SCHEMA", "structured session data was not found"
            )
        try:
            decoded = base64.b64decode(match.group(1).strip(), validate=True)
            if len(decoded) > MAX_PAYLOAD_BYTES:
                raise MemoryledgerError(
                    "RUN_TOO_LARGE", "session payload exceeds size limit"
                )
            data = json.loads(decoded)
        except MemoryledgerError:
            raise
        except (ValueError, json.JSONDecodeError) as exc:
            raise MemoryledgerError(
                "INVALID_RUN_PAYLOAD", "invalid session-data"
            ) from exc
        if not isinstance(data, dict):
            raise MemoryledgerError(
                "UNSUPPORTED_RUN_SCHEMA", "unsupported session schema"
            )
        if data.get("schema") == SESSION_V1_SCHEMA:
            return MemoryLedgerSessionV1Adapter().decode(decoded)

        header = data.get("header")
        entries = data.get("entries")
        if not isinstance(header, dict) or header.get("type") != "session":
            raise MemoryledgerError(
                "UNSUPPORTED_RUN_SCHEMA", "unsupported session schema"
            )
        if not isinstance(entries, list):
            raise MemoryledgerError(
                "UNSUPPORTED_RUN_SCHEMA", "unsupported session schema"
            )
        return self._decode_export(header, entries)

    def _decode_export(self, header: dict[str, Any], entries: list[Any]) -> DecodedRun:
        events: list[RunEvent] = []
        source_types: dict[str, str] = {}
        for raw in entries:
            if not isinstance(raw, dict) or raw.get("type") != "message":
                continue
            if raw.get("visible") is False or str(
                raw.get("visibility", "")
            ).lower() in {
                "hidden",
                "private",
                "reasoning",
            }:
                continue
            source_event_id = str(raw.get("id", ""))
            if not source_event_id:
                continue
            message = raw.get("message")
            if not isinstance(message, dict):
                message = {}
            role = str(message.get("role", "")).lower()
            text = self._visible_text(message)
            if not text or len(text) > MAX_ENTRY_CHARS:
                continue

            if role == "user":
                kind, source_type, event_role = "user_message", "user_message", "user"
            elif role == "assistant":
                kind, source_type, event_role = (
                    "assistant_summary",
                    "assistant_summary",
                    "assistant",
                )
            elif role in {"toolresult", "tool_result", "tool"}:
                kind, source_type, event_role = "tool_result", "command_outcome", "tool"
            else:
                continue

            tool = str(message.get("toolName", ""))
            if event_role == "tool" and tool:
                prefix = f"tool {tool}"
                is_error = message.get("isError") is True
                if is_error:
                    prefix += " error"
                text = f"{prefix}: {text}"
            event = RunEvent(
                id=event_id_for_sequence(len(events) + 1),
                kind=kind,
                source_event_id=source_event_id,
                timestamp=self._string(raw.get("timestamp")),
                role=event_role,
                text=text,
                tool=tool if event_role == "tool" else "",
                outcome=("error" if message.get("isError") is True else "")
                if event_role == "tool"
                else "",
            )
            events.append(event)
            source_types[event.id] = source_type

        return DecodedRun(
            source=self._string(header.get("source")) or self.name,
            source_session_id=self._string(header.get("id")),
            events=events,
            started_at=self._string(header.get("started_at")),
            ended_at=self._string(header.get("ended_at")),
            visibility=self._string(header.get("visibility")) or "visible",
            source_types=source_types,
            source_format="structured-html-session",
        )

    @staticmethod
    def _visible_text(message: dict[str, Any]) -> str:
        parts: list[str] = []
        content = message.get("content")
        if not isinstance(content, list):
            return ""
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
        return "\n".join(parts).strip()

    @staticmethod
    def _string(value: object) -> str:
        return value if isinstance(value, str) else ""
