"""Safe marker-owned migration for the historical linked-docs directory."""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import cast

from ..errors import MemoryledgerError
from ..guardrails import safe_to_replace
from ..models import GENERATED_MARKER
from ..project import resolve_workspace, workspace_as_compat_config
from .plan_io import (
    PlanSerializationError,
    read_plan_file,
    serialize_plan,
    write_plan_file,
)

LINKED_DOCS_DIR = "linked-docs-dir"
LEGACY_DIR = "docs/agents"
CANONICAL_DIR = "agent_docs"


def _fingerprints(root: Path, paths: list[str]) -> dict[str, str]:
    return {rel: hashlib.sha256((root / rel).read_bytes()).hexdigest() for rel in paths}


class LinkedDocsDirMigration:
    name = LINKED_DOCS_DIR
    summary = "Migrate generated linked agent documents from docs/agents to agent_docs."

    def _plan_data(self, root: Path) -> dict[str, object]:
        workspace = resolve_workspace(root)
        config = workspace_as_compat_config(workspace)
        source = root / LEGACY_DIR
        generated: list[str] = []
        manual: list[str] = []
        if source.exists():
            for path in sorted(p for p in source.rglob("*") if p.is_file()):
                relative = path.relative_to(root).as_posix()
                if GENERATED_MARKER in path.read_text():
                    generated.append(relative)
                else:
                    manual.append(relative)
        pending = config.render.linked_docs_dir == CANONICAL_DIR and bool(generated)
        return {
            "from": LEGACY_DIR,
            "to": CANONICAL_DIR,
            "move": generated,
            "skip": manual,
            "pending": pending,
            "config_path": str(config.config_path),
            "config_sha256": hashlib.sha256(
                config.config_path.read_bytes()
            ).hexdigest(),
            "source_fingerprints": _fingerprints(root, generated),
        }

    def status(self, root: Path) -> Mapping[str, object]:
        data = self._plan_data(root)
        return {
            "name": self.name,
            "available": True,
            "applied": not bool(data["pending"]),
            "pending": bool(data["pending"]),
            "from": data["from"],
            "to": data["to"],
            "generated_files": len(cast(list[str], data["move"])),
            "manual_files": len(cast(list[str], data["skip"])),
        }

    def plan(
        self,
        root: Path,
        *,
        output: Path | None = None,
        adopt_project_uuid: bool = False,
    ) -> Mapping[str, object]:
        if adopt_project_uuid:
            raise MemoryledgerError(
                "INVALID_ARGUMENT",
                "--adopt-project-uuid only applies to storage-layout",
            )
        data = self._plan_data(root)
        migration_id = hashlib.sha256(
            json.dumps(data, sort_keys=True).encode()
        ).hexdigest()[:16]
        result: dict[str, object] = {
            "migration": self.name,
            "migration_id": migration_id,
            "plan_file": None,
            **data,
        }
        if output is not None:
            workspace = resolve_workspace(root)
            config = workspace_as_compat_config(workspace)
            path = output if output.is_absolute() else root / output
            write_plan_file(
                serialize_plan(
                    self.name,
                    migration_id,
                    config.project_uuid,
                    root,
                    {"directory": LEGACY_DIR},
                    {"directory": CANONICAL_DIR},
                    data,
                ),
                path,
            )
            result["plan_file"] = str(path)
        return result

    def apply(
        self,
        root: Path,
        *,
        plan_file: Path | None = None,
        dry_run: bool = False,
        adopt_project_uuid: bool = False,
    ) -> Mapping[str, object]:
        if adopt_project_uuid:
            raise MemoryledgerError(
                "INVALID_ARGUMENT",
                "--adopt-project-uuid only applies to storage-layout",
            )
        current = self._plan_data(root)
        if plan_file is not None:
            path = plan_file if plan_file.is_absolute() else root / plan_file
            try:
                saved = read_plan_file(path, expected_migration=self.name)
            except PlanSerializationError as exc:
                raise MemoryledgerError(
                    "INVALID_PLAN_FILE", str(exc), exc.details
                ) from exc
            domain = saved.get("domain")
            if (
                not isinstance(domain, dict)
                or domain.get("source_fingerprints") != current["source_fingerprints"]
                or domain.get("config_sha256") != current["config_sha256"]
            ):
                raise MemoryledgerError(
                    "STORAGE_MIGRATION_SOURCE_CHANGED",
                    "linked-doc source changed since the plan was written",
                )
        if not current["pending"]:
            return {"migration": self.name, **current, "mutated": False}
        if dry_run:
            return {
                "migration": self.name,
                **current,
                "mutated": False,
                "dry_run": True,
            }
        source = root / LEGACY_DIR
        target_root = root / CANONICAL_DIR
        moves = cast(list[str], current["move"])
        for rel in moves:
            destination = target_root / (root / rel).relative_to(source)
            safe_to_replace(destination)
        for rel in moves:
            source_path = root / rel
            destination = target_root / source_path.relative_to(source)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source_path), str(destination))
        workspace = resolve_workspace(root)
        config = workspace_as_compat_config(workspace)
        text = config.config_path.read_text()
        old = f'linked_docs_dir = "{CANONICAL_DIR}"'
        new = f'linked_docs_dir = "{CANONICAL_DIR}"'
        if old in text:
            from ledgercore.atomic import atomic_write_text

            atomic_write_text(config.config_path, text.replace(old, new, 1))
        return {"migration": self.name, **current, "mutated": True}

    def recover(
        self,
        root: Path,
        *,
        journal: Path,
        policy: str = "auto",
        dry_run: bool = False,
    ) -> Mapping[str, object]:
        raise MemoryledgerError(
            "FEATURE_UNAVAILABLE",
            "linked-docs-dir is atomic and idempotent; recover by rerunning apply",
        )

    def cleanup(
        self,
        root: Path,
        *,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Mapping[str, object]:
        return {"migration": self.name, "cleanup": "no-op", "dry_run": dry_run}


linked_docs_dir_migration = LinkedDocsDirMigration()
