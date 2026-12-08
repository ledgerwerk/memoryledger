from __future__ import annotations

import pytest
from ledgercore import Uuid7IdFormat

from memoryledger.models import (
    RUN_EVENT_KINDS,
    RunEvent,
    RunRecord,
    event_id_for_sequence,
    event_sequence,
    new_run_id,
    order_run_events,
)


def test_run_record_uses_uuid7_id_and_defaults_optional_metadata() -> None:
    record = RunRecord(
        id=new_run_id(),
        schema_version=1,
        source="fixture",
        source_session_id="session-01",
        imported_at="2026-12-08T12:00:00Z",
        source_digest="sha256:example",
        event_count=2,
        redaction_count=0,
        visibility="visible",
    )

    assert Uuid7IdFormat(prefix="run").is_valid(record.id)
    assert record.started_at == ""
    assert record.ended_at == ""
    assert record.git_head == ""
    assert record.branch == ""
    assert record.task == ""
    assert record.adapter == ""
    data = record.to_dict()
    data.pop("adapter")
    assert RunRecord.from_dict(data) == record
    with pytest.raises(ValueError, match="invalid run ID"):
        RunRecord(
            id="run-not-a-uuid",
            schema_version=1,
            source="fixture",
            source_session_id="session-01",
            imported_at="",
            source_digest="",
            event_count=0,
            redaction_count=0,
            visibility="visible",
        )


def test_run_events_use_supported_kinds_and_deterministic_ordered_ids() -> None:
    assert RUN_EVENT_KINDS == (
        "user_message",
        "assistant_summary",
        "tool_call",
        "tool_result",
        "command",
        "test_result",
        "file_change",
        "correction",
        "other",
    )
    first_id = event_id_for_sequence(1)
    second_id = event_id_for_sequence(2)
    third_id = event_id_for_sequence(3)
    assert (first_id, second_id, third_id) == (
        "event-0001",
        "event-0002",
        "event-0003",
    )
    assert event_sequence(third_id) == 3

    third = RunEvent(
        id=third_id,
        kind="tool_result",
        source_event_id="tool-3",
        timestamp="2026-12-08T12:00:03Z",
        role="tool",
        text="done",
    )
    first = RunEvent(
        id=first_id,
        kind="user_message",
        source_event_id="user-1",
        timestamp="2026-12-08T12:00:01Z",
        role="user",
        text="Start task.",
    )
    second = RunEvent(
        id=second_id,
        kind="assistant_summary",
        source_event_id="assistant-2",
        timestamp="2026-12-08T12:00:02Z",
        role="assistant",
        text="I will inspect the project.",
    )

    assert [event.id for event in order_run_events([third, first, second])] == [
        first_id,
        second_id,
        third_id,
    ]
    assert first.tool == ""
    assert first.outcome == ""
    assert first.paths == []
    assert first.content_hash == ""
    assert RunEvent.from_dict(first.to_dict()) == first

    with pytest.raises(ValueError, match="positive"):
        event_id_for_sequence(0)
    with pytest.raises(ValueError, match="invalid run event ID"):
        RunEvent(
            id="event-0000",
            kind="other",
            source_event_id="",
            timestamp="",
            role="",
            text="",
        )
    with pytest.raises(ValueError, match="invalid run event kind"):
        RunEvent(
            id=event_id_for_sequence(1),
            kind="hidden_reasoning",
            source_event_id="",
            timestamp="",
            role="assistant",
            text="",
        )
