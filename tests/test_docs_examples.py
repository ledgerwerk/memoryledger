from __future__ import annotations

import json
from pathlib import Path

from memoryledger.storage import default_config_text


def test_legacy_rendering_and_storage_examples(runner, work: Path) -> None:
    assert (
        runner.invoke(
            __import__("memoryledger.cli", fromlist=["app"]).app, ["init"]
        ).exit_code
        == 0
    )
    created = runner.invoke(
        __import__("memoryledger.cli", fromlist=["app"]).app,
        ["memory", "create", "--kind", "rule", "--title", "Use plans", "--stdin"],
        input="Always plan.\n",
    )
    assert created.exit_code == 0, created.output
    accepted = runner.invoke(
        __import__("memoryledger.cli", fromlist=["app"]).app,
        ["review", "accept", "memory-0001", "--reason", "User approved."],
    )
    assert accepted.exit_code == 0, accepted.output
    for command in (
        ["preview"],
        ["build"],
        ["export"],
        ["storage", "where"],
        ["storage", "validate"],
    ):
        result = runner.invoke(
            __import__("memoryledger.cli", fromlist=["app"]).app, command
        )
        assert result.exit_code == 0, f"{command}: {result.output}"
    status = runner.invoke(
        __import__("memoryledger.cli", fromlist=["app"]).app,
        ["--json", "status"],
    )
    assert status.exit_code == 0, status.output
    assert json.loads(status.output)["result"]["memories"] == 1


def test_vnext_quickstart_examples(runner, work: Path) -> None:
    app = __import__("memoryledger.cli", fromlist=["app"]).app
    assert runner.invoke(app, ["init"]).exit_code == 0

    source = work / "memoryledger" / "retrieve.py"
    source.parent.mkdir()
    source.write_text("def retrieve():\n    return []\n", encoding="utf-8")
    captured = runner.invoke(
        app,
        [
            "--json",
            "remember",
            "--type",
            "lesson",
            "--summary",
            "Keep recall tied to the current task",
            "--scope",
            "repo",
            "--source",
            "agent",
            "--path",
            "memoryledger/retrieve.py",
            "--admission",
            "not_cheaply_derivable",
            "--admission",
            "future_use",
            "--admission",
            "changes_future_action",
            "--text",
            "A durable lesson should change a future action.",
        ],
    )
    assert captured.exit_code == 0, captured.output
    memory = json.loads(captured.output)["result"]
    assert memory["status"] == "candidate"

    accepted = runner.invoke(
        app,
        [
            "review",
            "accept",
            memory["id"],
            "--reason",
            "Evidence was checked and the user approved this constraint.",
        ],
    )
    assert accepted.exit_code == 0, accepted.output

    commands = [
        ["--json", "verify"],
        [
            "--json",
            "context",
            "--task",
            "Fix a retrieval regression",
            "--path",
            "memoryledger/retrieve.py",
            "--budget-chars",
            "2500",
        ],
        [
            "--json",
            "recall",
            "--query",
            "retrieval regression",
            "--path",
            "memoryledger/retrieve.py",
            "--max-items",
            "5",
            "--budget-chars",
            "2000",
            "--explain-score",
        ],
    ]
    for command in commands:
        result = runner.invoke(app, command)
        assert result.exit_code == 0, f"{command}: {result.output}"
        assert json.loads(result.output)["ok"] is True

    known = work / "known.py"
    known.write_text("PROJECT_ID = 'current'\n", encoding="utf-8")

    def remember_user_decision(summary: str, text: str):
        result = runner.invoke(
            app,
            [
                "--json",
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
                "The user explicitly selected this decision.",
                "--path",
                "known.py",
                "--text",
                text,
            ],
        )
        assert result.exit_code == 0, result.output
        return json.loads(result.output)["result"]

    earlier = remember_user_decision(
        "Use the earlier retrieval ordering", "Preserve the previous ordering."
    )
    replacement = remember_user_decision(
        "Use deterministic retrieval ordering",
        "Order retrieved records deterministically.",
    )
    superseded = runner.invoke(
        app,
        [
            "supersede",
            earlier["id"],
            "--by",
            replacement["id"],
            "--reason",
            "The accepted decision replaces the earlier ordering.",
        ],
    )
    assert superseded.exit_code == 0, superseded.output

    handoff_body = "## Next action\n\nRun the focused retrieval test.\n"
    handoff = runner.invoke(
        app,
        [
            "--json",
            "handoff",
            "create",
            "--task",
            "Fix retrieval regression",
            "--stdin",
        ],
        input=handoff_body,
    )
    assert handoff.exit_code == 0, handoff.output
    handoff_id = json.loads(handoff.output)["result"]["id"]
    shown = runner.invoke(app, ["--json", "handoff", "show"])
    assert shown.exit_code == 0, shown.output
    closed = runner.invoke(app, ["--json", "handoff", "close", handoff_id])
    assert closed.exit_code == 0, closed.output


def test_adoption_preview_and_migration_plan(runner, work: Path, monkeypatch) -> None:
    source = work / "AGENTS.md"
    source.write_text("# Local rules\n\nKeep tests focused.\n", encoding="utf-8")
    app = __import__("memoryledger.cli", fromlist=["app"]).app
    assert runner.invoke(app, ["init"]).exit_code == 0
    adoption = runner.invoke(app, ["agents", "adopt", "AGENTS.md", "--json"])
    assert adoption.exit_code == 0, adoption.output
    assert json.loads(adoption.output)["result"]["proposals"]
    legacy = work / "legacy"
    legacy.mkdir()
    monkeypatch.chdir(legacy)
    (legacy / "memoryledger.toml").write_text(
        default_config_text("legacy", ".memoryledger"),
        encoding="utf-8",
    )
    migration = runner.invoke(
        app, ["migrate", "plan", "storage-layout", "--output", "plan.toml"]
    )
    assert migration.exit_code == 0, migration.output
    assert (legacy / "plan.toml").exists()
