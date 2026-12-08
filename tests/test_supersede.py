from __future__ import annotations

import json

from .conftest import invoke_ok


def _remember_user_decision(runner, summary: str, content: str) -> None:
    invoke_ok(
        runner,
        [
            "remember",
            "--type",
            "decision",
            "--summary",
            summary,
            "--scope",
            "repo",
            "--source",
            "user",
            "--reason",
            f"User explicitly decided: {summary}",
            "--text",
            content,
        ],
    )


def test_supersede_persists_relation_and_keeps_old_memory_readable(
    runner, work
) -> None:
    invoke_ok(runner, ["init"])
    _remember_user_decision(runner, "Old decision", "Use the old identity.")
    _remember_user_decision(runner, "Replacement decision", "Use the new identity.")

    result = invoke_ok(
        runner,
        [
            "--json",
            "supersede",
            "memory-0001",
            "--by",
            "memory-0002",
            "--reason",
            "The project selected a new canonical identity.",
        ],
    )
    payload = json.loads(result.output)["result"]
    assert payload["superseded_validity_status"] == "superseded"
    assert payload["replacement_validity_status"] == "active"

    old = json.loads(
        invoke_ok(
            runner,
            ["--json", "memory", "show", "memory-0001", "--content"],
        ).output
    )["result"]
    replacement = json.loads(
        invoke_ok(runner, ["--json", "memory", "show", "memory-0002"]).output
    )["result"]
    assert old["status"] == "accepted"
    assert old["validity_status"] == "superseded"
    assert old["content"] == "Use the old identity.\n"
    assert replacement["validity_status"] == "active"
    assert replacement["relations"]["supersedes"] == ["memory-0001"]

    verification = json.loads(invoke_ok(runner, ["--json", "verify"]).output)
    assert verification["result"]["relations"] == []
