from __future__ import annotations

import json
from pathlib import Path

from memoryledger.adapters.sessions import SESSION_V1_SCHEMA
from memoryledger.cli import app
from memoryledger.command_catalog import CATALOG
from memoryledger.consolidation import DREAM_ID_FORMAT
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


def test_readme_experience_workflow_commands(runner, work: Path) -> None:
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(
        encoding="utf-8"
    )
    catalog_paths = {entry.path for entry in CATALOG.entries}
    commands = (
        "ingest",
        "run list",
        "run verify",
        "dream prepare",
        "dream apply",
        "review list",
    )
    for command in commands:
        assert command in catalog_paths
        assert f"memoryledger {command}" in readme

    assert runner.invoke(app, ["init"]).exit_code == 0
    session_file = work / "session.json"
    session_file.write_text(
        json.dumps(
            {
                "schema": SESSION_V1_SCHEMA,
                "session": {"id": "readme-fixture", "source": "fixture-harness"},
                "entries": [
                    {
                        "id": "event-source-01",
                        "type": "user_message",
                        "timestamp": "2026-12-08T12:00:00Z",
                        "text": "Use the shared storage resolver.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    ingested = runner.invoke(app, ["ingest", "--file", str(session_file), "--json"])
    assert ingested.exit_code == 0, ingested.output
    run_id = json.loads(ingested.output)["result"]["run_id"]

    listing = runner.invoke(app, ["run", "list", "--json"])
    assert listing.exit_code == 0, listing.output
    assert json.loads(listing.output)["result"]["runs"][0]["id"] == run_id
    verified = runner.invoke(app, ["run", "verify", run_id, "--json"])
    assert verified.exit_code == 0, verified.output
    assert json.loads(verified.output)["result"]["ok"] is True

    source = work / "memoryledger" / "storage.py"
    source.parent.mkdir()
    source.write_text("def resolve_storage():\n    return None\n", encoding="utf-8")
    prepared = runner.invoke(
        app,
        [
            "dream",
            "prepare",
            "--run",
            run_id,
            "--task",
            "Preserve the storage migration invariant",
            "--path",
            "memoryledger/storage.py",
            "--json",
        ],
    )
    assert prepared.exit_code == 0, prepared.output

    proposals_file = work / "proposals.json"
    proposals_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "dream_id": DREAM_ID_FORMAT.new(),
                "run_ids": [run_id],
                "proposals": [
                    {
                        "proposal_id": "readme-proposal",
                        "kind": "lesson",
                        "summary": "Use the shared storage resolver",
                        "content": "Load project storage using the shared resolver.",
                        "scope": "file",
                        "scope_path": "memoryledger/storage.py",
                        "admission": [
                            "not_cheaply_derivable",
                            "future_use",
                            "changes_future_action",
                        ],
                        "applies_when": ["Loading project storage paths"],
                        "invalidates_when": ["The shared resolver is removed"],
                        "evidence_events": [f"{run_id}#event-0001"],
                        "anchors": [
                            {"kind": "path", "path": "memoryledger/storage.py"}
                        ],
                        "relations": {},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    applied = runner.invoke(
        app, ["dream", "apply", "--file", str(proposals_file), "--json"]
    )
    assert applied.exit_code == 0, applied.output
    assert json.loads(applied.output)["result"]["outcomes"][0]["action"] == "created"
    reviewed = runner.invoke(app, ["review", "list"])
    assert reviewed.exit_code == 0, reviewed.output
