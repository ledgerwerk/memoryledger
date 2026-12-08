from __future__ import annotations

import json
from pathlib import Path

from memoryledger.adapters.sessions import SESSION_V1_SCHEMA
from memoryledger.cli import app

from .conftest import invoke_ok


def _session_payload(text: str, session_id: str) -> bytes:
    return json.dumps(
        {
            "schema": SESSION_V1_SCHEMA,
            "session": {
                "id": session_id,
                "source": "fixture-harness",
                "started_at": "2026-12-08T11:59:00Z",
                "ended_at": "2026-12-08T12:00:00Z",
            },
            "entries": [
                {
                    "id": "user-1",
                    "type": "user_message",
                    "timestamp": "2026-12-08T11:59:30Z",
                    "text": text,
                }
            ],
        }
    ).encode()


def test_run_list_and_show_are_read_only_and_resolve_exact_event_ids(
    runner, work: Path
) -> None:
    invoke_ok(runner, ["init"])
    empty = json.loads(invoke_ok(runner, ["run", "list", "--json"]).output)["result"]
    assert empty == {"count": 0, "runs": []}

    run_ids = []
    for index, text in enumerate(
        ("first sanitized message", "second sanitized message")
    ):
        session_file = work / f"session-{index}.json"
        session_file.write_bytes(_session_payload(text, f"session-{index}"))
        result = json.loads(
            invoke_ok(
                runner,
                ["ingest", "--file", str(session_file), "--json"],
            ).output
        )
        run_ids.append(result["result"]["run_id"])

    runs_dir = work / ".ledger/memoryledger/data/runs"
    run_dir = runs_dir / run_ids[0]
    before = {path.name: path.read_bytes() for path in run_dir.iterdir()}

    listing = json.loads(invoke_ok(runner, ["run", "list", "--json"]).output)["result"]
    assert listing["count"] == 2
    listed_ids = [run["id"] for run in listing["runs"]]
    assert listed_ids == sorted(run_ids)

    shown = json.loads(invoke_ok(runner, ["run", "show", run_ids[0], "--json"]).output)[
        "result"
    ]
    assert shown["run"]["id"] == run_ids[0]
    assert [event["id"] for event in shown["events"]] == ["event-0001"]

    exact_event = json.loads(
        invoke_ok(
            runner,
            ["run", "show", run_ids[0], "--event", "event-0001", "--json"],
        ).output
    )["result"]["event"]
    assert exact_event["id"] == "event-0001"
    assert exact_event["text"] == "first sanitized message"

    missing = runner.invoke(
        app,
        ["run", "show", run_ids[0], "--event", "event-00010", "--json"],
    )
    assert missing.exit_code != 0
    assert "RUN_EVENT_NOT_FOUND" in missing.output
    assert {path.name: path.read_bytes() for path in run_dir.iterdir()} == before
