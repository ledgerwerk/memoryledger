from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

import ledgercore
from ledgercore.atomic import atomic_write_text

from .errors import MemoryledgerError
from .guardrails import validate_content
from .models import Config

_HANDOFF_ID_RE = re.compile(r"handoff-\d{4}")


@dataclass(frozen=True)
class Handoff:
    id: str
    task: str
    status: str
    expires_when: str
    created_at: str
    closed_at: str
    body: str

    def to_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "task": self.task,
            "status": self.status,
            "expires_when": self.expires_when,
            "created_at": self.created_at,
            "closed_at": self.closed_at,
            "body": self.body,
        }


def _handoff_dir(config: Config) -> Path:
    return config.storage_dir / "handoffs"


def _handoff_path(config: Config, handoff_id: str) -> Path:
    if not _HANDOFF_ID_RE.fullmatch(handoff_id):
        raise MemoryledgerError(
            "INVALID_HANDOFF_ID", f"Invalid handoff ID: {handoff_id}"
        )
    return _handoff_dir(config) / f"{handoff_id}.md"


def _read_handoff(path: Path) -> Handoff:
    try:
        data, body = ledgercore.split_front_matter_text(
            path.read_text(encoding="utf-8")
        )
        return Handoff(
            id=str(data["id"]),
            task=str(data["task"]),
            status=str(data["status"]),
            expires_when=str(data["expires_when"]),
            created_at=str(data["created_at"]),
            closed_at=str(data.get("closed_at", "")),
            body=body.lstrip("\n"),
        )
    except Exception as exc:
        raise MemoryledgerError(
            "INVALID_HANDOFF_FILE", f"Invalid handoff file: {path}"
        ) from exc


def _write_handoff(config: Config, handoff: Handoff) -> None:
    data = {
        "id": handoff.id,
        "task": handoff.task,
        "status": handoff.status,
        "expires_when": handoff.expires_when,
        "created_at": handoff.created_at,
        "closed_at": handoff.closed_at,
    }
    text = ledgercore.render_front_matter_text(
        data, f"\n{handoff.body.rstrip()}\n", key_order=list(data)
    )
    atomic_write_text(_handoff_path(config, handoff.id), text)


def list_handoffs(config: Config) -> list[Handoff]:
    directory = _handoff_dir(config)
    if not directory.exists():
        return []
    return [_read_handoff(path) for path in sorted(directory.glob("handoff-*.md"))]


def create_handoff(config: Config, task: str, body: str) -> Handoff:
    if not task.strip():
        raise MemoryledgerError("EMPTY_HANDOFF_TASK", "handoff task must be non-empty")
    validate_content(body)
    directory = _handoff_dir(config)
    directory.mkdir(parents=True, exist_ok=True)
    existing_ids = [handoff.id for handoff in list_handoffs(config)]
    handoff_id = ledgercore.next_prefixed_id("handoff", existing_ids, width=4)
    handoff = Handoff(
        id=handoff_id,
        task=task.strip(),
        status="active",
        expires_when="task_closed",
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        closed_at="",
        body=body.rstrip() + "\n",
    )
    _write_handoff(config, handoff)
    return handoff


def show_handoff(config: Config, handoff_id: str | None = None) -> Handoff:
    if handoff_id is not None:
        path = _handoff_path(config, handoff_id)
        if not path.exists():
            raise MemoryledgerError("NOT_FOUND", f"Handoff not found: {handoff_id}")
        return _read_handoff(path)
    handoffs = list_handoffs(config)
    if not handoffs:
        raise MemoryledgerError("NOT_FOUND", "No handoffs found")
    active = [handoff for handoff in handoffs if handoff.status == "active"]
    return (active or handoffs)[-1]


def close_handoff(config: Config, handoff_id: str) -> Handoff:
    handoff = show_handoff(config, handoff_id)
    if handoff.status == "closed":
        return handoff
    if handoff.status != "active":
        raise MemoryledgerError(
            "INVALID_HANDOFF_STATUS",
            f"Cannot close handoff with status {handoff.status!r}",
        )
    closed = replace(
        handoff,
        status="closed",
        closed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    _write_handoff(config, closed)
    return closed
