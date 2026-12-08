from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from memoryledger.adapters.sessions import SESSION_V1_SCHEMA
from memoryledger.cli import app
from memoryledger.errors import MemoryledgerError
from memoryledger.experience import ExperienceStore
from memoryledger.ingest import ingest_payload

from .conftest import invoke_ok


def _session_payload() -> bytes:
    return json.dumps(
        {
            "schema": SESSION_V1_SCHEMA,
            "session": {
                "id": "fixture-session-01",
                "source": "fixture-harness",
                "started_at": "2026-12-08T11:59:00Z",
                "ended_at": "2026-12-08T12:00:00Z",
            },
            "entries": [
                {
                    "id": "user-1",
                    "type": "user_message",
                    "timestamp": "2026-12-08T11:59:30Z",
                    "text": "api_key=never-store-this-secret-value",
                },
                {
                    "id": "hidden-1",
                    "type": "thinking",
                    "text": "Never persist hidden reasoning.",
                },
            ],
        }
    ).encode()


def test_ingest_is_idempotent_and_stores_only_sanitized_experience(
    tmp_path: Path,
) -> None:
    store = ExperienceStore(tmp_path / "data")
    payload = _session_payload()

    first = ingest_payload(store, payload, source="codex")
    second = ingest_payload(store, payload, source="codex")

    assert first.run.id == second.run.id
    assert not first.duplicate
    assert second.duplicate
    assert first.run.adapter == "memoryledger-session-v1"
    assert first.run.source == "codex"
    assert first.run.source_session_id == "fixture-session-01"
    assert first.run.source_digest == f"sha256:{hashlib.sha256(payload).hexdigest()}"
    assert first.run.redaction_count == 1
    assert first.to_dict() == {
        "run_id": first.run.id,
        "source": "codex",
        "source_session_id": "fixture-session-01",
        "events": 1,
        "redactions": 1,
        "duplicate": False,
    }
    loaded_run, events = store.read_run(first.run.id)
    assert loaded_run == first.run
    assert len(events) == 1
    assert "never-store-this-secret-value" not in events[0].text
    assert "[REDACTED]" in events[0].text
    assert "Never persist hidden reasoning." not in events[0].text
    assert len(store.list_runs()) == 1

    different_source = ingest_payload(store, payload, source="another-harness")
    assert different_source.run.id != first.run.id
    assert not different_source.duplicate
    assert len(store.list_runs()) == 2


@pytest.mark.parametrize(
    ("fixture_name", "adapter", "source", "session_id", "event_count"),
    [
        (
            "session_v1.json",
            "memoryledger-session-v1",
            "fixture-session-v1",
            "fabricated-session-v1-01",
            2,
        ),
        (
            "legacy_session.html",
            "structured-run-html",
            "fixture-legacy-html",
            "fabricated-legacy-session-01",
            3,
        ),
    ],
)
def test_ingest_sanitized_fixture_files(
    runner, work: Path, fixture_name, adapter, source, session_id, event_count
) -> None:
    invoke_ok(runner, ["init"])
    fixture = Path(__file__).parent / "fixtures" / fixture_name
    result = json.loads(
        invoke_ok(runner, ["ingest", "--file", str(fixture), "--json"]).output
    )["result"]

    run, events = ExperienceStore(work / ".ledger/memoryledger/data").read_run(
        result["run_id"]
    )
    assert run.adapter == adapter
    assert run.source == source
    assert run.source_session_id == session_id
    assert run.event_count == event_count
    assert [event.id for event in events] == [
        f"event-{index:04d}" for index in range(1, event_count + 1)
    ]
    event_text = "\n".join(event.text for event in events)
    assert "Fictional note" in event_text
    assert "Synthetic hidden reasoning" not in event_text
    memories = list((work / ".ledger/memoryledger/data/memories").glob("memory-*.md"))
    assert memories == []


def test_ingest_rejects_unknown_formats_and_schemas(tmp_path: Path) -> None:
    store = ExperienceStore(tmp_path / "data")
    with pytest.raises(MemoryledgerError, match="UNSUPPORTED_SESSION_SCHEMA"):
        ingest_payload(store, b'{"schema":"unknown"}')
    with pytest.raises(MemoryledgerError, match="UNSUPPORTED_SESSION_FORMAT"):
        ingest_payload(store, _session_payload(), format="unknown")
    assert store.list_runs() == []


def test_ingest_cli_supports_file_and_stdin_without_creating_memories(
    runner, work: Path
) -> None:
    invoke_ok(runner, ["init"])
    payload = _session_payload()
    session_file = work / "session.json"
    session_file.write_bytes(payload)

    first = json.loads(
        invoke_ok(
            runner,
            [
                "ingest",
                "--file",
                str(session_file),
                "--source",
                "codex",
                "--json",
            ],
        ).output
    )
    assert first["result"]["source"] == "codex"
    assert first["result"]["duplicate"] is False

    duplicate = runner.invoke(
        app,
        [
            "ingest",
            "--stdin",
            "--format",
            "memoryledger-session-v1",
            "--source",
            "codex",
            "--json",
        ],
        input=payload.decode(),
    )
    assert duplicate.exit_code == 0
    duplicate_result = json.loads(duplicate.output)["result"]
    assert duplicate_result["run_id"] == first["result"]["run_id"]
    assert duplicate_result["duplicate"] is True

    memories_dir = work / ".ledger/memoryledger/data/memories"
    assert list(memories_dir.glob("memory-*.md")) == []


def test_current_run_environment_bridge_supports_ingest_and_legacy_import(
    runner, work: Path
) -> None:
    invoke_ok(runner, ["init"])
    missing = runner.invoke(
        app,
        ["ingest", "--current", "--json"],
        env={"MEMORYLEDGER_CURRENT_RUN_FILE": ""},
    )
    assert missing.exit_code != 0
    assert "CURRENT_RUN_UNAVAILABLE" in missing.output
    payload = _session_payload()
    session_file = work / "current-session.json"
    session_file.write_bytes(payload)
    env = {
        "MEMORYLEDGER_CURRENT_RUN_FILE": str(session_file),
        "MEMORYLEDGER_CURRENT_RUN_FORMAT": "memoryledger-session-v1",
    }

    current = runner.invoke(app, ["ingest", "--current", "--json"], env=env)
    assert current.exit_code == 0, current.output
    current_result = json.loads(current.output)["result"]
    stored_run, _events = ExperienceStore(work / ".ledger/memoryledger/data").read_run(
        current_result["run_id"]
    )
    assert stored_run.adapter == "memoryledger-session-v1"
    assert current_result["duplicate"] is False

    legacy = runner.invoke(app, ["import", "current-run", "--json"], env=env)
    assert legacy.exit_code == 0, legacy.output
    legacy_result = json.loads(legacy.output)["result"]
    assert legacy_result["run_id"] == current_result["run_id"]
    assert legacy_result["duplicate"] is True
    assert list((work / ".ledger/memoryledger/data/memories").glob("memory-*.md")) == []


def test_current_run_environment_bridge_respects_configuration(
    runner, work: Path
) -> None:
    invoke_ok(runner, ["init"])
    config = work / ".ledger/memoryledger/config.toml"
    config.write_text(
        config.read_text().replace(
            "allow_current_run = true", "allow_current_run = false"
        )
    )
    session_file = work / "current-session.json"
    session_file.write_bytes(_session_payload())

    result = runner.invoke(
        app,
        ["ingest", "--current", "--json"],
        env={"MEMORYLEDGER_CURRENT_RUN_FILE": str(session_file)},
    )
    assert result.exit_code != 0
    assert "CURRENT_RUN_DISABLED" in result.output
