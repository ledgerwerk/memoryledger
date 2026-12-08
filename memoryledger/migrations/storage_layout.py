"""Ledgercore-backed migration from legacy Memoryledger storage."""

from __future__ import annotations

import shutil
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal, cast

import ledgercore

from ..config import render_tool_config, tool_config_from_legacy
from ..errors import MemoryledgerError
from ..legacy import load_legacy_data
from ..migration import (
    MigrationPlan,
    _target_manifest,
    build_plan,
    find_legacy_config,
)
from ..migrations.plan_io import (
    PlanSerializationError,
    read_plan_file,
    serialize_plan,
    write_plan_file,
)

STORAGE_LAYOUT = "storage-layout"


def _result_mapping(result: object) -> dict[str, object]:
    """Convert a Ledgercore result or assessment to JSON-safe data."""
    values: dict[str, object] = {}
    for name in (
        "migration_id",
        "phase",
        "items_completed",
        "source_removed",
        "journal_path",
        "recommendation",
        "resumable",
        "rollbackable",
        "complete",
        "blockers",
    ):
        if hasattr(result, name):
            value = getattr(result, name)
            values[name] = str(value) if isinstance(value, Path) else value
    return values


class StorageLayoutMigration:
    """Migrate legacy source data through Ledgercore schema-3 machinery."""

    name = STORAGE_LAYOUT
    summary = "Convert legacy memoryledger storage to canonical .ledger/ layout."

    def status(self, root: Path) -> Mapping[str, object]:
        legacy_config = find_legacy_config(root)
        legacy_data = root / ".memoryledger"
        manifest_path = root / ".ledger" / "ledger.toml"
        has_legacy = legacy_config is not None or legacy_data.exists()
        has_manifest = manifest_path.is_file()
        registration = None
        canonical_uuid = None
        if has_manifest:
            manifest = ledgercore.read_ledger_manifest(manifest_path)
            registration = manifest.ledgers.get("memoryledger")
            canonical_uuid = manifest.project_uuid
        if registration is not None and not has_legacy:
            state = "canonical"
        elif has_legacy and has_manifest:
            state = "migration-required"
        elif has_legacy:
            state = "legacy-only"
        else:
            state = "uninitialized"
        return {
            "name": self.name,
            "available": True,
            "state": state,
            "applied": state == "canonical",
            "has_legacy": has_legacy,
            "canonical_registered": registration is not None,
            "canonical_project_uuid": canonical_uuid,
        }

    def plan(
        self,
        root: Path,
        *,
        output: Path | None = None,
        adopt_project_uuid: bool = False,
    ) -> Mapping[str, object]:
        plan_obj = build_plan(root, adopt_project_uuid=adopt_project_uuid)
        details = plan_obj.to_dict()
        source = cast(Mapping[str, Any], details["source"])
        target = cast(Mapping[str, Any], details["target"])
        result: dict[str, object] = {
            "migration": self.name,
            "migration_id": plan_obj.migration_id,
            "plan_file": None,
            "details": details,
            "identity": details["identity"],
        }
        if output is not None:
            plan_path = output if output.is_absolute() else root / output
            write_plan_file(
                serialize_plan(
                    self.name,
                    plan_obj.migration_id,
                    plan_obj.canonical_project_uuid,
                    root,
                    source,
                    target,
                    details,
                    warnings=list(plan_obj.warnings),
                ),
                plan_path,
            )
            result["plan_file"] = str(plan_path)
        return result

    def apply(
        self,
        root: Path,
        *,
        plan_file: Path | None = None,
        dry_run: bool = False,
        adopt_project_uuid: bool = False,
    ) -> Mapping[str, object]:
        plan_obj = build_plan(root, adopt_project_uuid=adopt_project_uuid)
        if plan_file is not None:
            saved = self._read_and_validate_plan(root, plan_file, plan_obj)
            saved_domain = cast(Mapping[str, Any], saved.get("domain", {}))
            saved_identity = cast(Mapping[str, Any], saved_domain.get("identity", {}))
            if (
                saved_identity.get("adoption_authorized") is not True
                and adopt_project_uuid is False
            ):
                raise MemoryledgerError(
                    "PROJECT_UUID_MISMATCH",
                    "the reviewed plan requires explicit project UUID adoption",
                )
        if plan_obj.requires_adoption and not adopt_project_uuid:
            raise MemoryledgerError(
                "PROJECT_UUID_MISMATCH",
                "explicit project UUID adoption is required before migration writes",
            )
        if dry_run:
            return {
                **self.plan(root, adopt_project_uuid=adopt_project_uuid),
                "dry_run": True,
            }

        prepared = root / ".ledger" / "migrations" / plan_obj.migration_id / "prepared"
        self._prepare_source(plan_obj, prepared, adopt_project_uuid=adopt_project_uuid)
        manifest_data, _source_data = load_legacy_data(plan_obj.source_config)
        manifest = _target_manifest(
            root, manifest_data, adopt_project_uuid=adopt_project_uuid
        )
        data_binding = ledgercore.StorageBinding(
            1,
            3,
            manifest.project_uuid,
            manifest.project_name,
            "memoryledger",
            "data",
            "project",
        )
        config_binding = ledgercore.StorageBinding(
            1,
            3,
            manifest.project_uuid,
            manifest.project_name,
            "memoryledger",
            "config",
            "project",
        )
        prepared_data = prepared / "data"
        prepared_config = prepared / "config.toml"
        migration = ledgercore.StorageMigrationPlan(
            migration_id=plan_obj.migration_id,
            project_uuid=manifest.project_uuid,
            project_root=root,
            config_changes=manifest,
            items=(
                ledgercore.StorageMigrationItem(
                    component="config",
                    tool_name="memoryledger",
                    mount_name="config",
                    source=prepared_config,
                    destination=plan_obj.target_config,
                    source_binding=config_binding,
                    destination_binding=config_binding,
                    strategy="copy",
                    expected_source_fingerprint=ledgercore.fingerprint_storage_file(
                        prepared_config
                    ),
                    expected_before=ledgercore.DestinationPrecondition("absent"),
                    destination_kind="file",
                ),
                ledgercore.StorageMigrationItem(
                    component="mount",
                    tool_name="memoryledger",
                    mount_name="data",
                    source=prepared_data,
                    destination=plan_obj.target_data,
                    source_binding=data_binding,
                    destination_binding=data_binding,
                    strategy="copy",
                    expected_source_fingerprint=ledgercore.fingerprint_storage_directory(
                        prepared_data
                    ),
                    expected_before=ledgercore.DestinationPrecondition("absent"),
                    destination_kind="directory",
                ),
            ),
        )
        target_layout = ledgercore.resolve_ledger_layout(
            ledgercore.LedgerProjectLocator(
                root,
                root / ".ledger",
                root / ".ledger" / "ledger.toml",
                root / ".ledger" / "ledger.local.toml",
                "canonical",
            ),
            manifest,
            "memoryledger",
        )

        def finalize() -> None:
            ledgercore.initialize_config_binding(target_layout)

        validation = ledgercore.validate_storage_migration_plan(
            migration, project_root=root
        )
        if not validation.valid:
            raise MemoryledgerError(
                "STORAGE_MIGRATION_PLAN_INVALID", "; ".join(validation.errors)
            )
        result = ledgercore.execute_storage_migration(
            migration,
            hooks=ledgercore.StorageMigrationHooks(
                finalize=finalize, requires_finalization=True
            ),
            project_root=root,
        )
        return {"migration": self.name, **_result_mapping(result)}

    def recover(
        self,
        root: Path,
        *,
        journal: Path,
        policy: str = "auto",
        dry_run: bool = False,
    ) -> Mapping[str, object]:
        journal_path = journal if journal.is_absolute() else root / journal
        result = ledgercore.recover_storage_migration(
            journal_path,
            policy=cast(Literal["auto", "resume", "rollback"], policy),
            dry_run=dry_run,
            project_root=root,
        )
        return {"migration": self.name, **_result_mapping(result)}

    def cleanup(
        self,
        root: Path,
        *,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Mapping[str, object]:
        plan_obj = build_plan(root, adopt_project_uuid=True)
        journal = root / ".ledger" / "migrations" / f"{plan_obj.migration_id}.toml"
        try:
            inspection = ledgercore.inspect_storage_migration(journal)
        except Exception as exc:
            raise MemoryledgerError(
                "STORAGE_MIGRATION_INCOMPLETE",
                f"migration journal unavailable: {journal}",
            ) from exc
        if getattr(inspection, "phase", None) != "complete":
            raise MemoryledgerError(
                "STORAGE_MIGRATION_INCOMPLETE",
                "cleanup requires a completed Ledgercore migration",
            )
        if (plan_obj.source_data / "rendered").exists():
            raise MemoryledgerError(
                "LEGACY_CLEANUP_UNSAFE",
                "legacy rendered output requires explicit migration-specific review",
            )
        prepared = root / ".ledger" / "migrations" / plan_obj.migration_id / "prepared"
        write_lock = root / ".ledger" / "migrations" / "write.lock"
        removals = [plan_obj.source_config, plan_obj.source_data, prepared]
        if (
            write_lock.is_file()
            and write_lock.read_text().strip() == plan_obj.migration_id
        ):
            removals.append(write_lock)
        if confirm and not dry_run:
            for path in removals:
                if path.is_dir():
                    shutil.rmtree(path)
                elif path.exists():
                    path.unlink()
        return {
            "migration": self.name,
            "mutated": bool(confirm and not dry_run),
            "remove": [str(path) for path in removals],
        }

    @staticmethod
    def _read_and_validate_plan(
        root: Path, path: Path, current: MigrationPlan
    ) -> dict[str, object]:
        plan_path = path if path.is_absolute() else root / path
        try:
            saved = read_plan_file(plan_path, expected_migration=STORAGE_LAYOUT)
        except PlanSerializationError as exc:
            raise MemoryledgerError("INVALID_PLAN_FILE", str(exc), exc.details) from exc
        if Path(str(saved["project_root"])).resolve() != root.resolve():
            raise MemoryledgerError(
                "STORAGE_MIGRATION_PLAN_INVALID",
                "plan project root does not match --root",
            )
        domain = saved.get("domain")
        if not isinstance(domain, dict) or domain.get(
            "source"
        ) != current.to_dict().get("source"):
            raise MemoryledgerError(
                "STORAGE_MIGRATION_SOURCE_CHANGED",
                "legacy source changed since the plan was written",
            )
        return saved

    @staticmethod
    def _prepare_source(
        plan: MigrationPlan, prepared: Path, *, adopt_project_uuid: bool
    ) -> None:
        plan_obj = plan
        if prepared.exists():
            shutil.rmtree(prepared)
        prepared.mkdir(parents=True)
        manifest_data, source_data = load_legacy_data(plan_obj.source_config)
        config = replace(
            tool_config_from_legacy(manifest_data),
            ledger_version=plan_obj.target_version,
        )
        (prepared / "config.toml").write_text(
            render_tool_config(config), encoding="utf-8"
        )
        data = prepared / "data"
        data.mkdir()
        if source_data.exists():
            for child in source_data.iterdir():
                if child.name == "rendered" or child.name == "storage.yaml":
                    continue
                target = data / child.name
                if child.is_dir():
                    shutil.copytree(child, target)
                elif child.is_file():
                    shutil.copy2(child, target)
        ledgercore.write_yaml(
            data / "storage.yaml",
            {
                "next_memory_number": plan_obj.next_memory_number,
                "next_import_number": plan_obj.next_import_number,
            },
        )


storage_layout_migration = StorageLayoutMigration()
