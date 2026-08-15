"""Storage-v2 migration handler.

Converts sidecar-based memory records to single frontmatter Markdown files.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path

from ..errors import MemoryledgerError
from .plan_io import (
    PlanSerializationError,
    read_plan_file,
    serialize_plan,
    write_plan_file,
)

STORAGE_V2 = "storage-v2"


class StorageV2Migration:
    """Migration handler for storage-v2 tree replacement."""

    name = STORAGE_V2
    summary = "Convert sidecar memory records to single frontmatter Markdown files."

    def status(self, root: Path) -> Mapping[str, object]:
        """Check if storage-v2 migration is needed."""
        # Check if there are any sidecar-based records
        storage_dir = root / ".memoryledger" / "memories"
        if not storage_dir.exists():
            storage_dir = root / ".ledger" / "memoryledger" / "data" / "memories"

        has_sidecars = False
        if storage_dir.exists():
            for mem_dir in storage_dir.iterdir():
                if mem_dir.is_dir() and (mem_dir / "memory.yaml").exists():
                    has_sidecars = True
                    break

        return {
            "name": self.name,
            "available": True,
            "applied": not has_sidecars,
            "has_sidecars": has_sidecars,
        }

    def plan(
        self,
        root: Path,
        *,
        output: Path | None = None,
        adopt_project_uuid: bool = False,
    ) -> Mapping[str, object]:
        """Generate a read-only storage-v2 plan."""
        from ..project import resolve_workspace, workspace_as_compat_config
        from ..storage import Store

        if adopt_project_uuid:
            raise MemoryledgerError(
                "INVALID_ARGUMENT",
                "--adopt-project-uuid only applies to storage-layout",
            )
        workspace = resolve_workspace(root)
        config = workspace_as_compat_config(workspace)
        store = Store(config)
        domain = dict(store.storage_v2_plan())
        domain["source_fingerprints"] = self._source_fingerprints(config.storage_dir)
        migration_id = hashlib.sha256(
            json.dumps(domain, sort_keys=True).encode()
        ).hexdigest()[:16]
        payload: dict[str, object] = {
            "migration_id": migration_id,
            "plan_file": None,
            **domain,
        }
        if output is not None:
            plan_path = output if output.is_absolute() else root / output
            write_plan_file(
                serialize_plan(
                    self.name,
                    migration_id,
                    config.project_uuid,
                    config.root,
                    {"storage_dir": str(config.storage_dir)},
                    {"storage_dir": str(config.storage_dir)},
                    domain,
                ),
                plan_path,
            )
            payload["plan_file"] = str(plan_path)
        return payload

    def apply(
        self,
        root: Path,
        *,
        plan_file: Path | None = None,
        dry_run: bool = False,
        adopt_project_uuid: bool = False,
    ) -> Mapping[str, object]:
        """Apply storage-v2 migration."""
        from ..project import resolve_workspace, workspace_as_compat_config
        from ..storage import Store

        workspace = resolve_workspace(root)
        config = workspace_as_compat_config(workspace)
        store = Store(config)
        plan = self.plan(root)
        if dry_run:
            return {**plan, "dry_run": True, "changed": []}
        if plan_file is not None:
            plan_path = plan_file if plan_file.is_absolute() else root / plan_file
            try:
                saved = read_plan_file(plan_path, expected_migration=self.name)
            except PlanSerializationError as exc:
                raise MemoryledgerError(
                    "INVALID_PLAN_FILE", str(exc), getattr(exc, "details", None)
                ) from exc
            if Path(str(saved["project_root"])).resolve() != root.resolve():
                raise MemoryledgerError(
                    "STORAGE_MIGRATION_PLAN_INVALID",
                    "storage-v2 plan project root does not match --root",
                )
            domain = saved.get("domain")
            if not isinstance(domain, dict) or domain.get(
                "source_fingerprints"
            ) != plan.get("source_fingerprints"):
                raise MemoryledgerError(
                    "STORAGE_MIGRATION_SOURCE_CHANGED",
                    "storage-v2 source changed since the plan was written",
                )
        return store.migrate_storage_v2(backup=True)

    @staticmethod
    def _source_fingerprints(storage_dir: Path) -> dict[str, str]:
        result: dict[str, str] = {}
        base = storage_dir / "memories"
        legacy_dirs = sorted(path.parent for path in base.glob("memory-*/memory.yaml"))
        for legacy_dir in legacy_dirs:
            for path in sorted(legacy_dir.rglob("*")):
                if path.is_file():
                    result[path.relative_to(storage_dir).as_posix()] = hashlib.sha256(
                        path.read_bytes()
                    ).hexdigest()
        return result

    def recover(
        self,
        root: Path,
        *,
        journal: Path,
        policy: str = "auto",
        dry_run: bool = False,
    ) -> Mapping[str, object]:
        """Recover from a storage-v2 migration."""
        from ..errors import MemoryledgerError

        raise MemoryledgerError(
            "FEATURE_UNAVAILABLE",
            "storage-v2 recovery is not yet implemented.",
        )

    def cleanup(
        self,
        root: Path,
        *,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Mapping[str, object]:
        """Clean up after storage-v2 migration."""
        return {"name": self.name, "cleanup": "no-op", "dry_run": dry_run}


# Singleton instance
storage_v2_migration = StorageV2Migration()
