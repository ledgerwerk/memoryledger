from __future__ import annotations

from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]

from .conftest import invoke_ok


def test_init_creates_config_and_storage(runner, work: Path) -> None:
    invoke_ok(runner, ["init"])
    assert (work / ".ledger/ledger.toml").exists()
    assert (work / ".ledger/memoryledger/config.toml").exists()
    assert (work / ".ledger/memoryledger/data/storage.yaml").exists()
    assert not (work / "memoryledger.toml").exists()


def test_hidden_init(runner, work: Path) -> None:
    result = runner.invoke(
        __import__("memoryledger.cli", fromlist=["app"]).app,
        ["init", "--hidden-config"],
    )
    assert result.exit_code == 1
    assert not (work / ".memoryledger.toml").exists()


def test_init_registers_into_existing_shared_manifest(runner, work: Path) -> None:
    manifest = work / ".ledger/ledger.toml"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(
        """schema_version = 3

[project]
uuid = "82ea4a76-da9f-4b09-95f6-04f610717c92"
name = "spokenform"

# preserve me
[ledgers.taskledger.mounts.data]
storage = "external"
root = "../ledger"

[ledgers.taskledger.mounts.indexes]
storage = "cache"

[ledgers.releaseledger.mounts.data]
storage = "project"

[ledgers.releaseledger.mounts.indexes]
storage = "cache"
""",
        encoding="utf-8",
    )

    invoke_ok(runner, ["init"])
    first_text = manifest.read_text(encoding="utf-8")
    invoke_ok(runner, ["init"])
    second_text = manifest.read_text(encoding="utf-8")
    parsed = tomllib.loads(second_text)

    assert second_text == first_text
    assert parsed["project"]["uuid"] == "82ea4a76-da9f-4b09-95f6-04f610717c92"
    assert parsed["project"]["name"] == "spokenform"
    assert "# preserve me" in second_text
    assert parsed["ledgers"]["taskledger"]["mounts"]["data"]["storage"] == "external"
    assert parsed["ledgers"]["taskledger"]["mounts"]["data"]["root"] == "../ledger"
    assert parsed["ledgers"]["releaseledger"]["mounts"]["data"]["storage"] == "project"
    assert parsed["ledgers"]["releaseledger"]["mounts"]["indexes"]["storage"] == "cache"
    assert parsed["ledgers"]["memoryledger"]["mounts"]["data"]["storage"] == "project"
    assert (
        parsed["ledgers"]["memoryledger"]["mounts"]["artifacts"]["storage"] == "cache"
    )
    assert (work / ".ledger/memoryledger/config.toml").exists()
    assert (work / ".ledger/memoryledger/.ledger-project.toml").exists()
    assert (work / ".ledger/memoryledger/data/.ledger-project.toml").exists()
    assert (work / ".ledger/memoryledger/data/storage.yaml").exists()
    assert (work / ".ledger/memoryledger/data/memories").is_dir()
    assert (work / ".ledger/memoryledger/data/imports").is_dir()


def test_init_does_not_bypass_legacy_migration(runner, work: Path) -> None:
    manifest = work / ".ledger/ledger.toml"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(
        """schema_version = 3

[project]
uuid = "82ea4a76-da9f-4b09-95f6-04f610717c92"
name = "spokenform"

[ledgers.taskledger.mounts.data]
storage = "project"
""",
        encoding="utf-8",
    )
    (work / "memoryledger.toml").write_text(
        """[project]
uuid = "82ea4a76-da9f-4b09-95f6-04f610717c92"
name = "spokenform"

[storage]
memoryledger_dir = ".memoryledger"
""",
        encoding="utf-8",
    )

    result = runner.invoke(
        __import__("memoryledger.cli", fromlist=["app"]).app,
        ["init"],
    )

    assert result.exit_code != 0
    assert "migration_required" in result.output
    assert "[ledgers.memoryledger" not in manifest.read_text(encoding="utf-8")
    assert not (work / ".ledger/memoryledger/config.toml").exists()
