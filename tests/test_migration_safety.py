from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .conftest import invoke_ok


def _tree_digest(root: Path) -> str:
    entries: list[str] = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_file():
            entries.append(
                f"{relative}\0{hashlib.sha256(path.read_bytes()).hexdigest()}"
            )
        else:
            entries.append(f"{relative}\0<dir>")
    return hashlib.sha256("\n".join(entries).encode()).hexdigest()


def _sidecar(work: Path) -> Path:
    path = work / ".ledger/memoryledger/data/memories/memory-0001"
    path.mkdir(parents=True)
    (path / "memory.yaml").write_text(
        "id: memory-0001\n"
        "kind: rule\n"
        "title: R\n"
        "status: candidate\n"
        "priority: 100\n"
        "scope: global\n"
        "scope_path: ''\n"
        "render_target: root_agents\n"
        "source: cli\n"
        "created_at: old\n"
        "updated_at: old\n"
        "version: 1\n"
        "tags: []\n"
    )
    (path / "content.md").write_text("Rule.\n")
    return path


def test_storage_v2_dry_run_is_filesystem_read_only(runner, work: Path) -> None:
    invoke_ok(runner, ["init"])
    _sidecar(work)
    before = _tree_digest(work / ".ledger")
    result = json.loads(
        invoke_ok(
            runner,
            ["--json", "migrate", "apply", "storage-v2", "--dry-run"],
        ).output
    )
    assert result["schema"] == "ledgerwerk.cli.v1"
    assert result["result"]["dry_run"] is True
    assert _tree_digest(work / ".ledger") == before


def test_storage_v2_plan_rejects_changed_source_before_writes(
    runner, work: Path
) -> None:
    invoke_ok(runner, ["init"])
    sidecar = _sidecar(work)
    plan_file = work / ".ledger/migrations/storage-v2.json"
    invoke_ok(
        runner,
        [
            "--json",
            "migrate",
            "plan",
            "storage-v2",
            "--output",
            str(plan_file),
        ],
    )
    (sidecar / "content.md").write_text("Changed.\n")
    result = runner.invoke(
        __import__("memoryledger.cli", fromlist=["app"]).app,
        [
            "--json",
            "migrate",
            "apply",
            "storage-v2",
            "--plan-file",
            str(plan_file),
        ],
    )
    assert result.exit_code == 4
    payload = json.loads(result.output)
    assert payload["error"]["code"] == "storage_migration_source_changed"
    assert sidecar.exists()
    assert not (work / ".ledger/memoryledger/data/memories/memory-0001.md").exists()


def test_storage_v2_plan_fingerprints_nested_sidecar_files(tmp_path: Path) -> None:
    from memoryledger.migrations.storage_v2 import StorageV2Migration

    storage_dir = tmp_path / ".ledger/memoryledger/data"
    memory_dir = storage_dir / "memories/memory-0001"
    memory_dir.mkdir(parents=True)
    (memory_dir / "memory.yaml").write_text("id: memory-0001\n")
    version = memory_dir / "versions/v0001.yaml"
    version.parent.mkdir()
    version.write_text("version: 1\n")

    fingerprints = StorageV2Migration._source_fingerprints(storage_dir)

    assert "memories/memory-0001/versions/v0001.yaml" in fingerprints


def test_storage_v2_apply_backs_up_before_removal_and_is_idempotent(
    runner, work: Path
) -> None:
    invoke_ok(runner, ["init"])
    _sidecar(work)
    invoke_ok(runner, ["--json", "migrate", "apply", "storage-v2"])
    backup = work / ".ledger/memoryledger/data/memories/memory-0001.legacy-backup"
    assert backup.is_dir()
    assert (backup / "memory.yaml").exists()
    second = json.loads(
        invoke_ok(runner, ["--json", "migrate", "apply", "storage-v2"]).output
    )
    assert second["result"]["changed"] == []
