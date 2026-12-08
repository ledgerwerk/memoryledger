from __future__ import annotations

from pathlib import Path

import pytest

from memoryledger.errors import MemoryledgerError
from memoryledger.experience import ExperienceStore, event_content_hash
from memoryledger.guardrails import (
    MAX_NORMALIZED_RUN_CHARS,
    MAX_RUN_EVENT_CHARS,
    MAX_RUN_EVENTS,
)
from memoryledger.models import RunEvent, RunRecord, event_id_for_sequence, new_run_id


def _run(event_count: int) -> RunRecord:
    return RunRecord(
        id=new_run_id(),
        schema_version=1,
        source="fixture",
        source_session_id="session-01",
        imported_at="2026-12-08T12:00:00Z",
        source_digest="sha256:source",
        event_count=event_count,
        redaction_count=1,
        visibility="visible",
        started_at="2026-12-08T11:59:00Z",
        ended_at="2026-12-08T12:00:00Z",
    )


def _event(sequence: int, text: str) -> RunEvent:
    return RunEvent(
        id=event_id_for_sequence(sequence),
        kind="user_message",
        source_event_id=f"source-{sequence}",
        timestamp=f"2026-12-08T12:00:0{sequence}Z",
        role="user",
        text=text,
    )


def test_experience_store_round_trips_ordered_runs_and_hashes_read_only(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    store = ExperienceStore(data_dir)
    run = _run(event_count=2)
    second = _event(2, "Second event.")
    first = _event(1, "First event.")

    assert store.list_runs() == []
    assert not store.runs_dir.exists()
    stored_run = store.write_run(run, [second, first])
    run_dir = store.runs_dir / run.id
    manifest_path = run_dir / "run.yaml"
    events_path = run_dir / "events.jsonl"
    manifest_before = manifest_path.read_bytes()
    events_before = events_path.read_bytes()

    assert stored_run == run
    assert manifest_path.exists()
    assert events_path.exists()
    assert [event.id for event in store.get_events(run.id)] == [
        event_id_for_sequence(1),
        event_id_for_sequence(2),
    ]
    loaded_run, loaded_events = store.read_run(run.id)
    assert loaded_run == run
    assert [event.text for event in loaded_events] == ["First event.", "Second event."]
    assert [event.content_hash for event in loaded_events] == [
        event_content_hash(first),
        event_content_hash(second),
    ]
    assert all(event.content_hash.startswith("sha256:") for event in loaded_events)
    assert store.list_runs() == [run]
    assert manifest_path.read_bytes() == manifest_before
    assert events_path.read_bytes() == events_before

    with pytest.raises(MemoryledgerError, match="RUN_ALREADY_EXISTS"):
        store.write_run(run, [first, second])


def test_experience_store_rejects_malformed_event_rows(tmp_path: Path) -> None:
    store = ExperienceStore(tmp_path / "data")
    run = _run(event_count=1)
    store.write_run(run, [_event(1, "Visible event.")])
    events_path = store.runs_dir / run.id / "events.jsonl"
    events_path.write_text('{"id": not-json}\n', encoding="utf-8")

    with pytest.raises(MemoryledgerError, match="INVALID_RUN_EVENTS"):
        store.get_events(run.id)


def test_experience_store_rejects_count_and_event_sequence_mismatches(
    tmp_path: Path,
) -> None:
    store = ExperienceStore(tmp_path / "data")
    run = _run(event_count=2)

    with pytest.raises(MemoryledgerError, match="RUN_EVENT_COUNT_MISMATCH"):
        store.write_run(run, [_event(1, "Only one event.")])
    with pytest.raises(MemoryledgerError, match="INVALID_RUN_EVENT_ORDER"):
        store.write_run(run, [_event(1, "First."), _event(3, "Skipped second.")])
    assert not store.runs_dir.exists()


def test_experience_store_redacts_before_persisting(tmp_path: Path) -> None:
    store = ExperienceStore(tmp_path / "data")
    run = _run(event_count=1)
    secret = "never-store-this-secret-value"
    event = _event(1, f"api_key={secret}")

    stored_run = store.write_run(run, [event])
    loaded_run, loaded_events = store.read_run(run.id)

    assert stored_run.redaction_count == run.redaction_count + 1
    assert loaded_run.redaction_count == stored_run.redaction_count
    assert secret not in loaded_events[0].text
    assert "[REDACTED]" in loaded_events[0].text
    assert loaded_events[0].content_hash == event_content_hash(loaded_events[0])
    assert secret not in (store.runs_dir / run.id / "run.yaml").read_text()


def test_experience_store_enforces_event_count_and_run_text_limits(
    tmp_path: Path,
) -> None:
    count_store = ExperienceStore(tmp_path / "count-limit")
    too_many = MAX_RUN_EVENTS + 1
    with pytest.raises(MemoryledgerError, match="RUN_TOO_LARGE"):
        count_store.write_run(
            _run(event_count=too_many),
            [_event(index, "Visible.") for index in range(1, too_many + 1)],
        )
    assert not count_store.runs_dir.exists()

    size_store = ExperienceStore(tmp_path / "size-limit")
    event_count = MAX_NORMALIZED_RUN_CHARS // MAX_RUN_EVENT_CHARS + 1
    with pytest.raises(MemoryledgerError, match="RUN_TOO_LARGE"):
        size_store.write_run(
            _run(event_count=event_count),
            [
                _event(index, "safe output. " * 400)
                for index in range(1, event_count + 1)
            ],
        )
    assert not size_store.runs_dir.exists()
