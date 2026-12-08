from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from datetime import datetime, timezone

from .adapters.run_html import StructuredHTMLSessionAdapter
from .adapters.sessions import (
    MAX_SESSION_JSON_BYTES,
    MemoryLedgerSessionV1Adapter,
    SessionAdapter,
)
from .errors import MemoryledgerError
from .experience import ExperienceStore
from .models import RunRecord, new_run_id

MAX_INGEST_BYTES = MAX_SESSION_JSON_BYTES
SESSION_ADAPTERS: tuple[SessionAdapter, ...] = (
    MemoryLedgerSessionV1Adapter(),
    StructuredHTMLSessionAdapter(),
)
FORMAT_ALIASES = {
    "memoryledger-session-v1": "memoryledger-session-v1",
    "memoryledger.session.v1": "memoryledger-session-v1",
    "structured-run-html": "structured-run-html",
    "run-html": "structured-run-html",
}


@dataclass(frozen=True)
class IngestResult:
    run: RunRecord
    duplicate: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "run_id": self.run.id,
            "source": self.run.source,
            "source_session_id": self.run.source_session_id,
            "events": self.run.event_count,
            "redactions": self.run.redaction_count,
            "duplicate": self.duplicate,
        }


def ingest_payload(
    store: ExperienceStore,
    payload: bytes,
    *,
    format: str = "auto",
    source: str | None = None,
) -> IngestResult:
    if len(payload) > MAX_INGEST_BYTES:
        raise MemoryledgerError("RUN_TOO_LARGE", "session input exceeds size limit")
    adapter = _select_adapter(payload, format)
    decoded = adapter.decode(payload)
    if source:
        decoded = replace(decoded, source=source)

    source_digest = f"sha256:{hashlib.sha256(payload).hexdigest()}"
    for existing in store.list_runs():
        if (
            existing.adapter == adapter.name
            and existing.source == decoded.source
            and existing.source_digest == source_digest
        ):
            return IngestResult(existing, duplicate=True)

    run = RunRecord(
        id=new_run_id(),
        schema_version=1,
        source=decoded.source,
        source_session_id=decoded.source_session_id,
        imported_at=datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        source_digest=source_digest,
        event_count=len(decoded.events),
        redaction_count=0,
        visibility=decoded.visibility,
        started_at=decoded.started_at,
        ended_at=decoded.ended_at,
        adapter=adapter.name,
    )
    return IngestResult(store.write_run(run, decoded.events), duplicate=False)


def _select_adapter(payload: bytes, format: str) -> SessionAdapter:
    if format == "auto":
        matches = [adapter for adapter in SESSION_ADAPTERS if adapter.detect(payload)]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise MemoryledgerError(
                "AMBIGUOUS_SESSION_FORMAT", "multiple session adapters matched input"
            )
        raise MemoryledgerError(
            "UNSUPPORTED_SESSION_SCHEMA", "no session adapter recognized input"
        )

    adapter_name = FORMAT_ALIASES.get(format, format)
    for adapter in SESSION_ADAPTERS:
        if adapter.name == adapter_name:
            return adapter
    raise MemoryledgerError("UNSUPPORTED_SESSION_FORMAT", f"Unknown format: {format}")
