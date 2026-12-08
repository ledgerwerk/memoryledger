from __future__ import annotations

import json
from pathlib import Path

from .conftest import invoke_ok


def test_handoff_lifecycle_is_persistent_and_separate_from_memories(
    runner, work: Path
) -> None:
    invoke_ok(runner, ["init"])
    task = "Continue storage migration implementation"
    body = "## Objective\n\nPreserve the current migration boundary.\n\n## Next action\n\nRun focused tests."
    created = json.loads(
        invoke_ok(
            runner,
            ["--json", "handoff", "create", "--task", task, "--text", body],
        ).output
    )["result"]

    assert created["id"] == "handoff-0001"
    assert created["status"] == "active"
    assert created["expires_when"] == "task_closed"
    assert created["body"] == body + "\n"

    shown = json.loads(invoke_ok(runner, ["--json", "handoff", "show"]).output)[
        "result"
    ]
    assert shown == created
    files = list(work.rglob("handoff-0001.md"))
    assert len(files) == 1
    assert "expires_when: task_closed" in files[0].read_text()

    memories = json.loads(invoke_ok(runner, ["memory", "list", "--json"]).output)
    assert memories["memories"] == []

    closed = json.loads(
        invoke_ok(runner, ["--json", "handoff", "close", "handoff-0001"]).output
    )["result"]
    assert closed["status"] == "closed"
    assert closed["closed_at"]
    assert closed["body"] == created["body"]
    assert (
        json.loads(
            invoke_ok(runner, ["--json", "handoff", "show", "handoff-0001"]).output
        )["result"]
        == closed
    )

    repeated_close = json.loads(
        invoke_ok(runner, ["--json", "handoff", "close", "handoff-0001"]).output
    )["result"]
    assert repeated_close == closed
