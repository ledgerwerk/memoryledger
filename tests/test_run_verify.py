from __future__ import annotations

import json
from pathlib import Path

from memoryledger.cli import app
from memoryledger.models import new_run_id

from .conftest import invoke_ok


def _ingest(runner, work: Path) -> str:
    session_file = work / "session.json"
    session_file.write_text(
        json.dumps(
            {
                "schema": "memoryledger.session.v1",
                "session": {"id": "verify-session", "source": "fixture-harness"},
                "entries": [
                    {
                        "id": "user-1",
                        "type": "user_message",
                        "timestamp": "2026-12-08T12:00:00Z",
                        "text": "A sanitized test event.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    result = json.loads(
        invoke_ok(runner, ["ingest", "--file", str(session_file), "--json"]).output
    )
    return result["result"]["run_id"]


def test_run_verify_checks_event_hashes_without_writes(runner, work: Path) -> None:
    invoke_ok(runner, ["init"])
    run_id = _ingest(runner, work)
    events_path = work / ".ledger/memoryledger/data/runs" / run_id / "events.jsonl"
    before = events_path.read_bytes()

    result = runner.invoke(app, ["run", "verify", run_id, "--json"])

    assert result.exit_code == 0, result.output
    verification = json.loads(result.output)["result"]
    assert verification["ok"] is True
    assert verification["checked_events"] == 1
    assert verification["events"][0]["ok"] is True
    assert (
        verification["events"][0]["stored_hash"]
        == verification["events"][0]["computed_hash"]
    )
    assert events_path.read_bytes() == before


def test_run_verify_reports_missing_run(runner, work: Path) -> None:
    invoke_ok(runner, ["init"])
    result = runner.invoke(app, ["run", "verify", new_run_id(), "--json"])

    assert result.exit_code != 0
    assert "RUN_NOT_FOUND" in result.output


def test_run_verify_reports_missing_events(runner, work: Path) -> None:
    invoke_ok(runner, ["init"])
    run_id = _ingest(runner, work)
    events_path = work / ".ledger/memoryledger/data/runs" / run_id / "events.jsonl"
    events_path.write_text("", encoding="utf-8")

    result = runner.invoke(app, ["run", "verify", run_id, "--json"])

    assert result.exit_code == 1
    verification = json.loads(result.output)["result"]
    assert verification["ok"] is False
    assert verification["checked_events"] == 0
    assert verification["issues"][0]["code"] == "RUN_EVENT_COUNT_MISMATCH"


def test_run_verify_reports_hash_mismatches(runner, work: Path) -> None:
    invoke_ok(runner, ["init"])
    run_id = _ingest(runner, work)
    events_path = work / ".ledger/memoryledger/data/runs" / run_id / "events.jsonl"
    event = json.loads(events_path.read_text(encoding="utf-8"))
    event["text"] = "Tampered after ingestion."
    events_path.write_text(json.dumps(event) + "\n", encoding="utf-8")
    before = events_path.read_bytes()

    result = runner.invoke(app, ["run", "verify", run_id, "--json"])

    assert result.exit_code == 1
    verification = json.loads(result.output)["result"]
    assert verification["ok"] is False
    assert verification["events"][0]["ok"] is False
    assert verification["issues"][0]["code"] == "RUN_EVENT_HASH_MISMATCH"
    assert events_path.read_bytes() == before
