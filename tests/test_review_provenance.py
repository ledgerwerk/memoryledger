from __future__ import annotations

import json

from .conftest import invoke_ok


def _create_candidates(runner, count: int) -> None:
    invoke_ok(runner, ["init"])
    for index in range(count):
        invoke_ok(
            runner,
            [
                "memory",
                "create",
                "--kind",
                "rule",
                "--title",
                f"Rule {index + 1}",
                "--text",
                "Always test.",
            ],
        )


def _evidence(runner, memory_id: str) -> list[dict[str, object]]:
    result = invoke_ok(runner, ["memory", "evidence", "list", memory_id, "--json"])
    return json.loads(result.output)["evidence"]


def test_review_transitions_record_reviewer_provenance(runner, work) -> None:
    _create_candidates(runner, 4)

    invoke_ok(
        runner,
        ["review", "accept", "memory-0001", "--reason", "Agent checked it."],
    )
    invoke_ok(
        runner,
        [
            "review",
            "reject",
            "memory-0002",
            "--reason",
            "External review rejected it.",
            "--reviewer",
            "external",
        ],
    )
    invoke_ok(
        runner,
        [
            "memory",
            "archive",
            "memory-0003",
            "--reason",
            "User archived it.",
            "--reviewer",
            "user",
        ],
    )
    invoke_ok(
        runner,
        [
            "review",
            "accept",
            "memory-0004",
            "--reason",
            "User approved it.",
            "--reviewer",
            "user",
        ],
    )

    agent_evidence = _evidence(runner, "memory-0001")[0]
    assert agent_evidence["kind"] == "review"
    assert agent_evidence["title"] == "Agent review"
    assert agent_evidence["excerpt"] == "Agent checked it."

    external_evidence = _evidence(runner, "memory-0002")[0]
    assert external_evidence["kind"] == "review"
    assert external_evidence["title"] == "External review"
    assert external_evidence["excerpt"] == "External review rejected it."

    archived_evidence = _evidence(runner, "memory-0003")[0]
    assert archived_evidence["kind"] == "user_approval"
    assert archived_evidence["title"] == "User review"
    assert archived_evidence["excerpt"] == "User archived it."

    user_evidence = _evidence(runner, "memory-0004")[0]
    assert user_evidence["kind"] == "user_approval"
    assert user_evidence["title"] == "User review"
    assert user_evidence["excerpt"] == "User approved it."


def test_invalid_reviewer_does_not_change_candidate(runner, work) -> None:
    _create_candidates(runner, 1)
    result = runner.invoke(
        __import__("memoryledger.cli", fromlist=["app"]).app,
        [
            "review",
            "accept",
            "memory-0001",
            "--reason",
            "Unknown reviewer.",
            "--reviewer",
            "operator",
        ],
    )

    assert result.exit_code != 0
    assert _evidence(runner, "memory-0001") == []
