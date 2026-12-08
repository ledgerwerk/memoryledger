from __future__ import annotations

import json

import pytest

from memoryledger.adapters.sessions import (
    MAX_SESSION_JSON_BYTES,
    MemoryLedgerSessionV1Adapter,
    SessionAdapter,
)
from memoryledger.errors import MemoryledgerError
from memoryledger.models import event_id_for_sequence


def test_session_v1_detects_and_decodes_visible_entries() -> None:
    payload = json.dumps(
        {
            "schema": "memoryledger.session.v1",
            "session": {
                "id": "fixture-session-01",
                "source": "coding-agent",
                "started_at": "2026-12-08T11:59:00Z",
                "ended_at": "2026-12-08T12:00:00Z",
            },
            "entries": [
                {
                    "id": "source-user-1",
                    "type": "user_message",
                    "timestamp": "2026-12-08T11:59:01Z",
                    "text": "Inspect the project.",
                },
                {
                    "id": "hidden-1",
                    "type": "thinking",
                    "text": "Do not persist hidden reasoning.",
                },
                {
                    "id": "source-command-2",
                    "type": "command_outcome",
                    "timestamp": "2026-12-08T11:59:30Z",
                    "text": "pytest tests/test_sample.py failed",
                    "outcome": "failed",
                },
                {
                    "id": "source-change-3",
                    "type": "file_change",
                    "timestamp": "2026-12-08T11:59:45Z",
                    "text": "Updated a source file.",
                    "paths": ["memoryledger/example.py"],
                },
            ],
        }
    ).encode()
    adapter: SessionAdapter = MemoryLedgerSessionV1Adapter()

    assert adapter.name == "memoryledger-session-v1"
    assert adapter.detect(payload)
    decoded = adapter.decode(payload)

    assert decoded.source == "coding-agent"
    assert decoded.source_session_id == "fixture-session-01"
    assert decoded.started_at == "2026-12-08T11:59:00Z"
    assert decoded.ended_at == "2026-12-08T12:00:00Z"
    assert [event.id for event in decoded.events] == [
        event_id_for_sequence(1),
        event_id_for_sequence(2),
        event_id_for_sequence(3),
    ]
    assert [event.source_event_id for event in decoded.events] == [
        "source-user-1",
        "source-command-2",
        "source-change-3",
    ]
    assert [event.kind for event in decoded.events] == [
        "user_message",
        "command",
        "file_change",
    ]
    assert decoded.events[0].timestamp == "2026-12-08T11:59:01Z"
    assert decoded.events[1].outcome == "failed"
    assert decoded.events[2].paths == ["memoryledger/example.py"]
    assert all("hidden reasoning" not in event.text for event in decoded.events)


def test_session_v1_skips_explicitly_hidden_and_unknown_entries() -> None:
    payload = json.dumps(
        {
            "schema": "memoryledger.session.v1",
            "entries": [
                {
                    "id": "hidden-1",
                    "type": "assistant_summary",
                    "visibility": "hidden",
                    "text": "Private summary.",
                },
                {
                    "id": "unknown-1",
                    "type": "unknown_provider_event",
                    "text": "Unknown event.",
                },
                {
                    "id": "visible-1",
                    "type": "assistant_summary",
                    "visible": True,
                    "text": "Visible summary.",
                },
            ],
        }
    ).encode()
    decoded = MemoryLedgerSessionV1Adapter().decode(payload)

    assert len(decoded.events) == 1
    assert decoded.events[0].source_event_id == "visible-1"
    assert decoded.events[0].role == "assistant"
    assert decoded.events[0].text == "Visible summary."


def test_session_v1_rejects_unknown_schemas_and_malformed_payloads() -> None:
    adapter = MemoryLedgerSessionV1Adapter()
    unknown = b'{"schema":"provider.session.v9","entries":[]}'
    malformed = b"not json"

    assert not adapter.detect(unknown)
    assert not adapter.detect(malformed)
    with pytest.raises(MemoryledgerError, match="UNSUPPORTED_SESSION_SCHEMA"):
        adapter.decode(unknown)
    with pytest.raises(MemoryledgerError, match="INVALID_SESSION_PAYLOAD"):
        adapter.decode(malformed)
    with pytest.raises(MemoryledgerError, match="INVALID_SESSION_PAYLOAD"):
        adapter.decode(b'{"schema":"memoryledger.session.v1","entries":{}}')


def test_session_v1_enforces_input_size_limit() -> None:
    adapter = MemoryLedgerSessionV1Adapter()
    payload = b" " * (MAX_SESSION_JSON_BYTES + 1)

    assert not adapter.detect(payload)
    with pytest.raises(MemoryledgerError, match="RUN_TOO_LARGE"):
        adapter.decode(payload)
