from __future__ import annotations

import json
from pathlib import Path

from .conftest import invoke_ok


CANONICAL_UUID = "4a9cdcde-c739-4bcc-a558-1903f3a40e28"
LEGACY_UUID = "54158654-ca08-4e84-a2ac-a71346fc67d5"


def _legacy_fixture(root: Path) -> Path:
    root.mkdir()
    (root / ".ledger").mkdir()
    (root / ".ledger/ledger.toml").write_text(
        f'''schema_version = 3

[project]
uuid = "{CANONICAL_UUID}"
name = "fixture"

[ledgers.releaseledger.mounts.data]
storage = "project"

[ledgers.taskledger.mounts.data]
storage = "external"
root = "../ledger"

[ledgers.documentledger.mounts.data]
storage = "project"
'''
    )
    (root / "memoryledger.toml").write_text(
        f'''[ledger]
code = "ml"

[project]
name = "fixture"
uuid = "{LEGACY_UUID}"

[storage]
memoryledger_dir = ".memoryledger"
'''
    )
    memory = root / ".memoryledger/memories/memory-0001.md"
    memory.parent.mkdir(parents=True)
    memory.write_text(
        "---\n"
        "id: memory-0001\n"
        "kind: rule\n"
        "title: Fixture rule\n"
        "status: candidate\n"
        "priority: 100\n"
        "scope: global\n"
        "scope_path: ''\n"
        "render_target: root_agents\n"
        "source: cli\n"
        "created_version: 1\n"
        "modified_version: 1\n"
        "---\n"
        "Keep the fixture deterministic.\n"
    )
    return root


def test_storage_layout_requires_explicit_uuid_adoption_and_preserves_ledgers(
    runner, work: Path
) -> None:
    fixture = _legacy_fixture(work / "fixture")
    plan_file = fixture / ".ledger/migrations/storage-layout.json"
    planned = json.loads(
        invoke_ok(
            runner,
            [
                "--root",
                str(fixture),
                "--json",
                "migrate",
                "plan",
                "storage-layout",
                "--output",
                str(plan_file),
            ],
        ).output
    )
    assert planned["result"]["identity"]["requires_adoption"] is True
    assert planned["result"]["identity"]["canonical_project_uuid"] == CANONICAL_UUID

    refused = runner.invoke(
        __import__("memoryledger.cli", fromlist=["app"]).app,
        [
            "--root",
            str(fixture),
            "--json",
            "migrate",
            "apply",
            "storage-layout",
            "--plan-file",
            str(plan_file),
        ],
    )
    assert refused.exit_code == 4
    assert not (fixture / ".ledger/memoryledger").exists()

    applied = json.loads(
        invoke_ok(
            runner,
            [
                "--root",
                str(fixture),
                "--json",
                "migrate",
                "apply",
                "storage-layout",
                "--plan-file",
                str(plan_file),
                "--adopt-project-uuid",
            ],
        ).output
    )
    assert applied["result"]["phase"] == "complete"
    journal = (
        fixture
        / ".ledger/migrations"
        / f"{planned['result']['migration_id']}.toml"
    )
    recovered = json.loads(
        invoke_ok(
            runner,
            [
                "--root",
                str(fixture),
                "--json",
                "migrate",
                "recover",
                "storage-layout",
                "--journal",
                str(journal),
                "--policy",
                "auto",
                "--dry-run",
            ],
        ).output
    )
    assert recovered["result"]["phase"] == "complete"
    manifest = (fixture / ".ledger/ledger.toml").read_text()
    assert 'uuid = "' + CANONICAL_UUID + '"' in manifest
    assert "releaseledger" in manifest
    assert "taskledger" in manifest
    assert (fixture / ".ledger/memoryledger/data/memories/memory-0001.md").exists()

    validation = json.loads(
        invoke_ok(
            runner,
            ["--root", str(fixture), "--json", "storage", "validate", "--strict"],
        ).output
    )
    assert validation["result"]["ok"] is True

    preview = json.loads(
        invoke_ok(
            runner,
            [
                "--root",
                str(fixture),
                "--json",
                "migrate",
                "cleanup",
                "storage-layout",
                "--dry-run",
            ],
        ).output
    )
    assert preview["result"]["mutated"] is False
    assert (fixture / "memoryledger.toml").exists()
    invoke_ok(
        runner,
        [
            "--root",
            str(fixture),
            "--json",
            "migrate",
            "cleanup",
            "storage-layout",
            "--yes",
        ],
    )
    assert not (fixture / "memoryledger.toml").exists()
    assert not (fixture / ".memoryledger").exists()
