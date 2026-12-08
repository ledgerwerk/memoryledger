from __future__ import annotations

import json

from memoryledger.cli import app

from .conftest import invoke_ok


def test_set_validity_records_reviewer_evidence(runner, work) -> None:
    invoke_ok(runner, ["init"])
    invoke_ok(
        runner,
        [
            "memory",
            "create",
            "--kind",
            "rule",
            "--title",
            "Rule",
            "--text",
            "Always test.",
        ],
    )

    invoke_ok(
        runner,
        [
            "memory",
            "set-validity",
            "memory-0001",
            "--status",
            "needs_review",
            "--reviewer",
            "agent",
            "--reason",
            "New evidence needs review.",
        ],
    )

    invoke_ok(
        runner,
        [
            "memory",
            "set-validity",
            "memory-0001",
            "--status",
            "active",
            "--reviewer",
            "user",
            "--reason",
            "User confirmed current validity.",
        ],
    )
    shown = json.loads(
        invoke_ok(runner, ["memory", "show", "memory-0001", "--json"]).output
    )
    assert shown["result"]["validity_status"] == "active"

    evidence = json.loads(
        invoke_ok(
            runner, ["memory", "evidence", "list", "memory-0001", "--json"]
        ).output
    )["evidence"]
    assert [(item["kind"], item["title"], item["excerpt"]) for item in evidence] == [
        ("review", "Agent validity review", "New evidence needs review."),
        ("user_approval", "User validity review", "User confirmed current validity."),
    ]


def test_superseded_validity_cannot_be_set_manually(runner, work) -> None:
    invoke_ok(runner, ["init"])
    invoke_ok(
        runner,
        [
            "memory",
            "create",
            "--kind",
            "rule",
            "--title",
            "Rule",
            "--text",
            "Always test.",
        ],
    )

    result = runner.invoke(
        app,
        [
            "memory",
            "set-validity",
            "memory-0001",
            "--status",
            "superseded",
            "--reason",
            "Use the supersede command instead.",
        ],
    )

    assert result.exit_code != 0
    shown = json.loads(
        invoke_ok(runner, ["memory", "show", "memory-0001", "--json"]).output
    )
    assert shown["result"]["validity_status"] == "active"
