from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import ledgercore

from .errors import MemoryledgerError
from .guardrails import (
    MAX_NORMALIZED_RUN_CHARS,
    MAX_RUN_EVENTS,
    sanitize_run_text,
)
from .models import (
    RUN_ID_FORMAT,
    RunEvent,
    RunRecord,
    event_id_for_sequence,
    order_run_events,
)


def event_content_hash(event: RunEvent) -> str:
    payload = event.to_dict()
    payload.pop("content_hash")
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return f"sha256:{hashlib.sha256(canonical.encode('utf-8')).hexdigest()}"


class ExperienceStore:
    """Persist immutable, sanitized session experience under the data mount."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.runs_dir = data_dir / "runs"

    def _run_dir(self, run_id: str) -> Path:
        if not RUN_ID_FORMAT.is_valid(run_id):
            raise MemoryledgerError("INVALID_RUN_ID", f"Invalid run ID: {run_id}")
        return self.runs_dir / run_id

    def write_run(self, run: RunRecord, events: list[RunEvent]) -> RunRecord:
        run_dir = self._run_dir(run.id)
        if run_dir.exists():
            raise MemoryledgerError(
                "RUN_ALREADY_EXISTS", f"Run already exists: {run.id}"
            )
        if len(events) > MAX_RUN_EVENTS:
            raise MemoryledgerError(
                "RUN_TOO_LARGE", f"Run exceeds the {MAX_RUN_EVENTS}-event limit"
            )
        if run.event_count != len(events):
            raise MemoryledgerError(
                "RUN_EVENT_COUNT_MISMATCH",
                f"Run records {run.event_count} events but received {len(events)}",
            )

        redactions = run.redaction_count
        normalized_chars = 0
        sanitized_events: list[RunEvent] = []
        for event in events:
            text = sanitize_run_text(event.text)
            tool = sanitize_run_text(event.tool)
            outcome = sanitize_run_text(event.outcome)
            paths = [sanitize_run_text(path) for path in event.paths]
            sanitized_fields = [text, tool, outcome, *paths]
            redactions += sum(value.redactions for value in sanitized_fields)
            normalized_chars += sum(len(value.text) for value in sanitized_fields)
            sanitized_events.append(
                replace(
                    event,
                    text=text.text,
                    tool=tool.text,
                    outcome=outcome.text,
                    paths=[path.text for path in paths],
                )
            )
        if normalized_chars > MAX_NORMALIZED_RUN_CHARS:
            raise MemoryledgerError(
                "RUN_TOO_LARGE", "Run exceeds the normalized text size limit"
            )

        run = replace(run, redaction_count=redactions)
        ordered = order_run_events(sanitized_events)
        expected_ids = [
            event_id_for_sequence(index) for index in range(1, len(ordered) + 1)
        ]
        if [event.id for event in ordered] != expected_ids:
            raise MemoryledgerError(
                "INVALID_RUN_EVENT_ORDER", "Run event IDs must be unique and contiguous"
            )
        stored_events = [
            replace(event, content_hash=event_content_hash(event)) for event in ordered
        ]
        run_dir.mkdir(parents=True, exist_ok=False)
        ledgercore.write_jsonl_objects(
            run_dir / "events.jsonl", [event.to_dict() for event in stored_events]
        )
        ledgercore.write_yaml(run_dir / "run.yaml", run.to_dict())
        return run

    def list_runs(self) -> list[RunRecord]:
        if not self.runs_dir.exists():
            return []
        runs = [
            self._load_run(manifest)
            for manifest in sorted(self.runs_dir.glob("*/run.yaml"))
        ]
        return sorted(runs, key=lambda run: run.id)

    def get_run(self, run_id: str) -> RunRecord:
        return self._load_run(self._run_dir(run_id) / "run.yaml")

    def get_events(self, run_id: str) -> list[RunEvent]:
        run_dir = self._run_dir(run_id)
        events_path = run_dir / "events.jsonl"
        try:
            result = ledgercore.load_jsonl_object_rows(
                events_path, label=f"events for run {run_id}"
            )
        except ledgercore.JsonStoreError as exc:
            raise MemoryledgerError("INVALID_RUN_EVENTS", str(exc)) from exc
        if result.issues:
            issues = ", ".join(
                f"line {issue.line}: {issue.code}" for issue in result.issues
            )
            raise MemoryledgerError(
                "INVALID_RUN_EVENTS", f"Malformed event rows for run {run_id}: {issues}"
            )

        events: list[RunEvent] = []
        for row in result.rows:
            try:
                events.append(RunEvent.from_dict(row.value))
            except (KeyError, TypeError, ValueError) as exc:
                raise MemoryledgerError(
                    "INVALID_RUN_EVENTS",
                    f"Invalid event row at line {row.line} for run {run_id}: {exc}",
                ) from exc

        expected_ids = [
            event_id_for_sequence(index) for index in range(1, len(events) + 1)
        ]
        if [event.id for event in events] != expected_ids:
            raise MemoryledgerError(
                "INVALID_RUN_EVENT_ORDER",
                f"Stored event IDs for run {run_id} are not contiguous and ordered",
            )
        return events

    def read_run(self, run_id: str) -> tuple[RunRecord, list[RunEvent]]:
        run = self.get_run(run_id)
        events = self.get_events(run_id)
        if run.event_count != len(events):
            raise MemoryledgerError(
                "RUN_EVENT_COUNT_MISMATCH",
                f"Run {run_id} records {run.event_count} events but stores {len(events)}",
            )
        return run, events

    def verify_run(self, run_id: str) -> dict[str, object]:
        run = self.get_run(run_id)
        issues: list[dict[str, str]] = []
        try:
            events = self.get_events(run_id)
        except MemoryledgerError as exc:
            return {
                "run_id": run.id,
                "ok": False,
                "event_count": run.event_count,
                "checked_events": 0,
                "events": [],
                "issues": [{"code": exc.code, "message": exc.message}],
            }

        if len(events) != run.event_count:
            issues.append(
                {
                    "code": "RUN_EVENT_COUNT_MISMATCH",
                    "message": (
                        f"Run records {run.event_count} events but stores {len(events)}"
                    ),
                }
            )

        event_checks: list[dict[str, object]] = []
        for event in events:
            computed_hash = event_content_hash(event)
            matches = bool(event.content_hash) and event.content_hash == computed_hash
            event_checks.append(
                {
                    "id": event.id,
                    "ok": matches,
                    "stored_hash": event.content_hash,
                    "computed_hash": computed_hash,
                }
            )
            if not matches:
                issues.append(
                    {
                        "code": "RUN_EVENT_HASH_MISMATCH",
                        "message": f"Stored content hash is invalid for {event.id}",
                    }
                )

        return {
            "run_id": run.id,
            "ok": not issues,
            "event_count": run.event_count,
            "checked_events": len(event_checks),
            "events": event_checks,
            "issues": issues,
        }

    @staticmethod
    def _load_run(manifest: Path) -> RunRecord:
        if not manifest.is_file():
            raise MemoryledgerError(
                "RUN_NOT_FOUND", f"Run not found: {manifest.parent.name}"
            )
        try:
            data = ledgercore.load_yaml_object(
                manifest, label=f"run manifest {manifest.parent.name}"
            )
            run = RunRecord.from_dict(data)
        except (ledgercore.YamlStoreError, KeyError, TypeError, ValueError) as exc:
            raise MemoryledgerError(
                "INVALID_RUN_RECORD", f"Cannot load run manifest {manifest}: {exc}"
            ) from exc
        if manifest.parent.name != run.id:
            raise MemoryledgerError(
                "INVALID_RUN_RECORD",
                f"Run manifest ID {run.id} does not match directory {manifest.parent.name}",
            )
        return run
