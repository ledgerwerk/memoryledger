from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from memoryledger.adapters.run_html import StructuredHTMLSessionAdapter
from memoryledger.errors import MemoryledgerError
from memoryledger.models import event_id_for_sequence


def _html(data: dict[str, object]) -> bytes:
    encoded = base64.b64encode(json.dumps(data).encode()).decode()
    return f'<script id="session-data">{encoded}</script>'.encode()


def test_html_adapter_decodes_canonical_session_fixture() -> None:
    fixture = Path(__file__).parent / "fixtures" / "run_session.html"
    payload = fixture.read_bytes()
    adapter = StructuredHTMLSessionAdapter()

    assert adapter.detect(payload)
    decoded = adapter.decode(payload)

    assert decoded.source_format == "memoryledger.session.v1"
    assert len(decoded.events) == 1
    assert decoded.events[0].id == event_id_for_sequence(1)
    assert decoded.events[0].source_event_id == "u1"
    assert decoded.source_types[decoded.events[0].id] == "user_message"
    assert "update AGENTS.md" in decoded.events[0].text
    assert "Never import this." not in str(decoded.events)


def test_html_adapter_decodes_visible_real_session_messages() -> None:
    payload = _html(
        {
            "header": {
                "type": "session",
                "id": "fixture-session",
                "source": "fixture-harness",
            },
            "entries": [
                {
                    "type": "message",
                    "id": "user-1",
                    "timestamp": "2026-12-08T12:00:00Z",
                    "message": {
                        "role": "user",
                        "content": [{"type": "text", "text": "Please inspect."}],
                    },
                },
                {
                    "type": "message",
                    "id": "assistant-2",
                    "message": {
                        "role": "assistant",
                        "content": [
                            {"type": "thinking", "text": "Hidden reasoning."},
                            {"type": "text", "text": "I found one issue."},
                        ],
                    },
                },
                {
                    "type": "message",
                    "id": "tool-3",
                    "message": {
                        "role": "toolResult",
                        "toolName": "pytest",
                        "isError": True,
                        "content": [{"type": "text", "text": "2 tests failed."}],
                    },
                },
            ],
        }
    )
    decoded = StructuredHTMLSessionAdapter().decode(payload)

    assert decoded.source == "fixture-harness"
    assert decoded.source_session_id == "fixture-session"
    assert [event.id for event in decoded.events] == [
        event_id_for_sequence(1),
        event_id_for_sequence(2),
        event_id_for_sequence(3),
    ]
    assert [event.kind for event in decoded.events] == [
        "user_message",
        "assistant_summary",
        "tool_result",
    ]
    assert decoded.events[0].timestamp == "2026-12-08T12:00:00Z"
    assert decoded.events[1].text == "I found one issue."
    assert "Hidden reasoning" not in str(decoded.events)
    assert decoded.events[2].text == "tool pytest error: 2 tests failed."
    assert decoded.events[2].outcome == "error"
    assert decoded.source_types[decoded.events[2].id] == "command_outcome"


def test_html_adapter_rejects_unknown_structured_formats() -> None:
    adapter = StructuredHTMLSessionAdapter()
    assert not adapter.detect(b"<html><body>plain export</body></html>")

    with pytest.raises(MemoryledgerError, match="UNSUPPORTED_RUN_SCHEMA"):
        adapter.decode(_html({"schema": "unknown.session.v1", "entries": []}))
    with pytest.raises(MemoryledgerError, match="INVALID_RUN_PAYLOAD"):
        adapter.decode(b'<script id="session-data">not-base64!</script>')
