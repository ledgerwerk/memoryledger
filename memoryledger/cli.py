from __future__ import annotations

import difflib
import json
import os
import sys
from pathlib import Path
from typing import Any, cast

import click
import typer
from ledgercore.cli import (
    CommonCLIState,
)

from . import __version__
from .adapters.agents_md import export_agents_md, render_agents_md
from .adopt import adopt, adoption_plan, verify_adoption
from .anchors import create_path_anchor, create_python_symbol_anchor
from .cli_common import (
    _read_input,
    emit_error,
    emit_success,
    resolve_global_state,
    state_with_local_json,
    translate_error,
)
from .command_results import NextActionResult
from .consolidation import (
    DEFAULT_DREAM_BUDGET_CHARS,
    MAX_DREAM_PROPOSAL_BYTES,
    apply_dream_proposals,
    prepare_dream_bundle,
)
from .context import build_context
from .errors import MemoryledgerError
from .evidence_scan import apply as apply_scan
from .evidence_scan import scan as scan_evidence
from .experience import ExperienceStore
from .guardrails import validate_generated_text, validate_memory, validate_scope_path
from .handoff import Handoff, close_handoff, create_handoff, show_handoff
from .ingest import MAX_INGEST_BYTES, IngestResult
from .ingest import ingest_payload as ingest_session_payload
from .intake import import_run_html as intake_run_html
from .intake import import_text as intake_text
from .migration import apply_plan, build_plan, cleanup_legacy, recover_plan, write_plan
from .models import (
    DURABLE_KINDS,
    EVIDENCE_KINDS,
    KINDS,
    RENDER_TARGETS,
    SCOPES,
    STATUSES,
    EvidenceRef,
)
from .project import (
    discover_storage,
    ensure_artifacts,
    resolve_workspace,
    workspace_as_compat_config,
)
from .render import export as export_rendered
from .render import render_all, write_rendered
from .retrieve import recall_memories, select_recall_items
from .review import transition
from .storage import (
    Store,
    init_workspace,
    linked_docs_dir_migration,
)
from .templates import (
    apply_template,
    find_template,
    load_global_config,
    remove_template,
    template_content,
)
from .verify import verify_memories

app = typer.Typer(
    no_args_is_help=True, help="Auditable long-term project memory ledger."
)
memory_app = typer.Typer(no_args_is_help=True, help="Create and manage memory records.")
evidence_app = typer.Typer(
    no_args_is_help=True, help="Manage memory evidence references."
)
review_app = typer.Typer(no_args_is_help=True, help="Review candidate memory records.")
import_app = typer.Typer(no_args_is_help=True, help="Import memory candidates.")
run_app = typer.Typer(no_args_is_help=True, help="Inspect stored session runs.")
dream_app = typer.Typer(
    no_args_is_help=True, help="Prepare and apply memory consolidation bundles."
)
handoff_app = typer.Typer(
    no_args_is_help=True, help="Manage short-lived task handoffs."
)
agents_app = typer.Typer(no_args_is_help=True, help="Run agent-oriented workflows.")
templates_app = typer.Typer(
    no_args_is_help=True, help="Deprecated template command aliases."
)
template_app = typer.Typer(no_args_is_help=True, help="Manage global memory templates.")
scan_app = typer.Typer(no_args_is_help=True, help="Scan repository evidence.")
schema_app = typer.Typer(
    no_args_is_help=True, help="Inspect supported schemas and values."
)
migrate_app = typer.Typer(
    no_args_is_help=True, help="Plan and apply storage migrations."
)
storage_app = typer.Typer(
    no_args_is_help=True, help="Inspect storage topology and bindings."
)
config_app = typer.Typer(
    no_args_is_help=True, help="Inspect and validate configuration."
)
app.add_typer(config_app, name="config")
app.add_typer(memory_app, name="memory")
memory_app.add_typer(evidence_app, name="evidence")
app.add_typer(review_app, name="review")
app.add_typer(import_app, name="import")
app.add_typer(run_app, name="run")
app.add_typer(dream_app, name="dream")
app.add_typer(handoff_app, name="handoff")
app.add_typer(agents_app, name="agents")
app.add_typer(templates_app, name="templates", hidden=True)  # deprecated alias
app.add_typer(template_app, name="template")
app.add_typer(scan_app, name="evidence")
app.add_typer(schema_app, name="schema")
app.add_typer(migrate_app, name="migrate")
app.add_typer(storage_app, name="storage")


def _json(data: object) -> None:
    """Legacy JSON helper - use emit_success in new code."""
    typer.echo(json.dumps(data, indent=2, sort_keys=True))


def get_state(ctx: typer.Context | None = None) -> CommonCLIState:
    """Get the one state object stored by the root Typer callback."""
    current: Any = ctx or click.get_current_context(silent=True)
    while current is not None:
        if current.obj and "state" in current.obj:
            return current.obj["state"]
        current = current.parent
    return CommonCLIState(tool="memoryledger", root=Path.cwd().resolve())


# Backward-compatible alias
_get_state = get_state


def _load_from_root(root: Path | None = None) -> tuple[Any, Any]:
    from .project import resolve_workspace, workspace_as_compat_config

    workspace = resolve_workspace(root)
    config = workspace_as_compat_config(workspace)
    return config, Store(config)


def _read_ingest_file(path: Path) -> bytes:
    if path.stat().st_size > MAX_INGEST_BYTES:
        raise MemoryledgerError("RUN_TOO_LARGE", "session input exceeds size limit")
    return path.read_bytes()


def _ingest_current_run(
    root: Path,
    *,
    format_override: str | None = None,
    source: str | None = None,
) -> IngestResult:
    current_file = os.environ.get("MEMORYLEDGER_CURRENT_RUN_FILE")
    if not current_file:
        raise MemoryledgerError(
            "CURRENT_RUN_UNAVAILABLE",
            "set MEMORYLEDGER_CURRENT_RUN_FILE to enable current-run ingestion",
        )

    _config, memory_store = _load_from_root(root)
    if not memory_store.config.allow_current_run:
        raise MemoryledgerError(
            "CURRENT_RUN_DISABLED", "current-run ingestion is disabled by configuration"
        )

    payload = _read_ingest_file(Path(current_file))
    selected_format = (
        os.environ.get("MEMORYLEDGER_CURRENT_RUN_FORMAT") or format_override or "auto"
    )
    experience_store = ExperienceStore(memory_store.config.storage_dir)
    return ingest_session_payload(
        experience_store, payload, format=selected_format, source=source
    )


def _load() -> tuple[Any, Any]:
    """Load the workspace selected by the root CLI state."""
    return _load_from_root(get_state().root)


def _handle_error(exc: Exception, state: CommonCLIState | None = None) -> None:
    if isinstance(exc, typer.Exit):
        raise exc
    cli_error = translate_error(exc)
    emit_error(state or get_state(), "", cli_error)


KIND_ALIASES = {"package-workflow": "procedure", "package_workflow": "procedure"}
SCOPE_ALIASES = {"project": "repo"}
RENDER_TARGET_ALIASES: dict[str, str] = {}


def _normalize_choice(name: str, value: str) -> str:
    aliases = {
        "kind": KIND_ALIASES,
        "scope": SCOPE_ALIASES,
        "render_target": RENDER_TARGET_ALIASES,
    }[name]
    return aliases.get(value, value)


def _validate_choice(name: str, value: str, choices: tuple[str, ...]) -> str:
    normalized = _normalize_choice(name, value)
    if normalized not in choices:
        valid = ", ".join(choices)
        raise MemoryledgerError(
            f"INVALID_{name.upper()}",
            f"invalid {name} '{value}'. Valid: {valid}",
        )
    return normalized


def _schema_values() -> dict[str, list[str]]:
    return {
        "kinds": list(KINDS),
        "scopes": list(SCOPES),
        "render_targets": list(RENDER_TARGETS),
        "statuses": list(STATUSES),
        "evidence_kinds": list(EVIDENCE_KINDS),
    }


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    version: bool = typer.Option(False, "--version", help="Show version and exit."),
    root: Path | None = typer.Option(None, "--root", help="Project root directory."),
    json_output: bool = typer.Option(
        False, "--json", help="JSON output (ledgerwerk.cli.v1 envelope)."
    ),
) -> None:
    if version:
        if json_output:
            from ledgercore.cli import SuccessEnvelope

            env = SuccessEnvelope(
                tool="memoryledger", command="version", result={"version": __version__}
            )
            typer.echo(env.to_json())
        else:
            typer.echo(f"memoryledger {__version__}")
        raise typer.Exit()
    state = resolve_global_state(root=root, json_output=json_output)
    ctx.ensure_object(dict)
    ctx.obj["state"] = state


@app.command()
def init(
    ctx: typer.Context,
    project_name: str | None = typer.Option(None, "--project-name"),
    memoryledger_dir: str = typer.Option(
        ".memoryledger", "--memoryledger-dir", hidden=True
    ),
    hidden_config: bool = typer.Option(False, "--hidden-config", hidden=True),
) -> None:
    """Initialize a new Memoryledger project."""
    state = get_state(ctx)
    try:
        config = init_workspace(
            project_name, memoryledger_dir, hidden_config, root=state.root
        )
        emit_success(state, "init", result={"config_path": str(config.config_path)})
    except Exception as exc:
        _handle_error(exc, state)


@app.command()
def status(
    ctx: typer.Context,
    check: bool = False,
    json_output: bool = typer.Option(False, "--json", hidden=True),
) -> None:
    """Show project status and memory counts."""
    state = get_state(ctx)
    if json_output:
        state = CommonCLIState(
            tool=state.tool, root=state.root, json_output=True, warnings=state.warnings
        )
    try:
        discovery = discover_storage(state.root)
        if discovery.status == "uninitialized":
            emit_success(state, "status", result={"ok": False, "configured": False})
            if check:
                raise typer.Exit(1)
            return
        config, store = _load_from_root(state.root)
        memories = store.all_memories()
        status_data: dict[str, object] = {
            "ok": True,
            "configured": True,
            "config": str(config.config_path),
            "storage": str(config.storage_dir),
            "memories": len(memories),
            "layout": discovery.status,
            "canonical": discovery.canonical_registered,
        }
        human = "\n".join(f"{k}: {v}" for k, v in status_data.items())
        emit_success(state, "status", result=status_data, human_output=human)
    except Exception as exc:
        _handle_error(exc, state)


@app.command()
def doctor(
    ctx: typer.Context, json_output: bool = typer.Option(False, "--json", hidden=True)
) -> None:
    """Run read-only project health diagnostics."""
    state = get_state(ctx)
    if json_output:
        state = CommonCLIState(
            tool=state.tool, root=state.root, json_output=True, warnings=state.warnings
        )
    try:
        config, _store = _load_from_root(state.root)
        discovery = discover_storage(state.root)
        issues: list[str] = []
        if not config.storage_dir.exists():
            issues.append("storage directory missing")
        result = {"ok": not issues, "issues": issues, "layout": discovery.status}
        human = "ok" if not issues else "issues: " + ", ".join(issues)
        emit_success(state, "doctor", result=result, human_output=human)
    except Exception as exc:
        _handle_error(exc, state)


@app.command()
def remember(
    ctx: typer.Context,
    kind: str = typer.Option(..., "--type"),
    summary: str = typer.Option(..., "--summary"),
    text: str | None = typer.Option(None, "--text"),
    file: Path | None = typer.Option(None, "--file"),
    stdin: bool = typer.Option(False, "--stdin"),
    scope: str = typer.Option(..., "--scope"),
    scope_path: str = typer.Option("", "--scope-path"),
    source: str = typer.Option("agent", "--source"),
    evidence_uri: str = typer.Option("", "--evidence-uri"),
    reason: str = typer.Option("", "--reason"),
    anchor_paths: list[str] = typer.Option([], "--path"),
    symbols: list[str] = typer.Option([], "--symbol"),
    admissions: list[str] = typer.Option([], "--admission"),
    json_output: bool = typer.Option(False, "--json", hidden=True),
) -> None:
    """Capture a scoped memory with explicit provenance and admission evidence."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        kind = _validate_choice("kind", kind, DURABLE_KINDS)
        scope = _validate_choice("scope", scope, SCOPES)
        if source not in {"user", "agent", "external"}:
            raise MemoryledgerError(
                "INVALID_SOURCE", "source must be one of: user, agent, external"
            )
        admission_values = {
            "not_cheaply_derivable",
            "future_use",
            "concrete_scope",
            "evidence",
            "invalidation_condition",
            "changes_future_action",
        }
        invalid_admissions = sorted(set(admissions) - admission_values)
        if invalid_admissions:
            raise MemoryledgerError(
                "INVALID_ADMISSION",
                "unsupported admission criteria: " + ", ".join(invalid_admissions),
            )
        if source == "user" and not reason.strip():
            raise MemoryledgerError(
                "MISSING_PROVENANCE", "user-sourced memories require --reason"
            )
        if source != "user" and len(set(admissions)) < 3:
            raise MemoryledgerError(
                "INSUFFICIENT_ADMISSION",
                "non-user memories require at least three distinct --admission criteria",
            )
        if (
            source != "user"
            and not evidence_uri.strip()
            and not anchor_paths
            and not symbols
        ):
            raise MemoryledgerError(
                "MISSING_PROVENANCE",
                "provide --evidence-uri, --path, or --symbol as provenance",
            )

        config, store = _load_from_root(state.root)
        validate_scope_path(config.root, scope_path)
        content = _read_input(text, file, stdin)
        anchors = [create_path_anchor(config.root, path) for path in anchor_paths]
        for value in symbols:
            path, separator, symbol = value.partition("::")
            if not separator or not path or not symbol:
                raise MemoryledgerError(
                    "INVALID_SYMBOL_ANCHOR",
                    "symbol anchors must use PATH::QUALIFIED_SYMBOL",
                )
            anchors.append(create_python_symbol_anchor(config.root, path, symbol))

        evidence_refs: list[EvidenceRef] = []
        evidence_paths = sorted({anchor.path for anchor in anchors})
        evidence_refs.extend(
            EvidenceRef(kind="file", title=f"Repository path {path}", uri=path)
            for path in evidence_paths
        )
        if evidence_uri.strip():
            evidence_refs.append(
                EvidenceRef(
                    kind="external",
                    title="Capture provenance",
                    uri=evidence_uri.strip(),
                )
            )
        if source == "user":
            evidence_refs.append(
                EvidenceRef(
                    kind="user_approval",
                    title="Explicit user decision",
                    uri=f"user-decision:{summary}",
                    excerpt=reason.strip(),
                )
            )

        evidence_lines = [f"Capture source: {source}"]
        if evidence_uri.strip():
            evidence_lines.append(f"Evidence URI: {evidence_uri.strip()}")
        if source == "user":
            evidence_lines.append(f"User decision: {reason.strip()}")
        if admissions:
            evidence_lines.append(
                "Admission criteria: " + ", ".join(sorted(set(admissions)))
            )
        memory = store.create(
            kind,
            summary,
            content,
            "\n".join(evidence_lines),
            scope,
            scope_path,
            "none",
            source=source,
            evidence_refs=evidence_refs,
            review_status="accepted" if source == "user" else "candidate",
            validity_status="active",
            anchors=anchors,
        )
        emit_success(
            state,
            "remember",
            result=memory.to_dict(),
            human_output=f"{memory.id}: {memory.status} ({memory.validity_status}) {memory.title}",
        )
    except Exception as exc:
        _handle_error(exc, state)


@app.command()
def context(
    ctx: typer.Context,
    task: str = typer.Option(..., "--task"),
    paths: list[str] = typer.Option([], "--path"),
    symbols: list[str] = typer.Option([], "--symbol"),
    commands: list[str] = typer.Option([], "--command"),
    workflows: list[str] = typer.Option([], "--workflow"),
    max_items: int = typer.Option(10, "--max-items"),
    budget_chars: int = typer.Option(2500, "--budget-chars"),
    explain_score: bool = typer.Option(False, "--explain-score"),
    include_handoff: bool = typer.Option(
        False, "--include-handoff", help="Include the active task handoff."
    ),
    json_output: bool = typer.Option(False, "--json", hidden=True),
) -> None:
    """Build a bounded task context with stale claims separated as warnings."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        config, store = _load_from_root(state.root)
        handoff: Handoff | None = None
        if include_handoff:
            try:
                current_handoff = show_handoff(config)
            except MemoryledgerError as exc:
                if exc.code != "NOT_FOUND":
                    raise
            else:
                if current_handoff.status == "active":
                    handoff = current_handoff
        memories = store.all_memories()
        contents = {memory.id: store.read_content(memory.id) for memory in memories}
        evidence_texts = {
            memory.id: store.read_evidence(memory.id) for memory in memories
        }
        result = build_context(
            state.root,
            memories,
            contents,
            task=task,
            paths=paths,
            symbols=symbols,
            commands=commands,
            workflows=workflows,
            evidence_texts=evidence_texts,
            max_items=max_items,
            budget_chars=budget_chars,
            explain_score=explain_score,
            handoff=handoff,
        )
        emit_success(
            state,
            "context",
            result=result.to_dict(contents),
            human_output=result.markdown,
        )
    except Exception as exc:
        _handle_error(exc, state)


@app.command()
def recall(
    ctx: typer.Context,
    query: str = typer.Option("", "--query"),
    paths: list[str] = typer.Option([], "--path"),
    symbols: list[str] = typer.Option([], "--symbol"),
    commands: list[str] = typer.Option([], "--command"),
    workflows: list[str] = typer.Option([], "--workflow"),
    max_items: int = typer.Option(10, "--max-items"),
    budget_chars: int = typer.Option(4000, "--budget-chars"),
    explain_score: bool = typer.Option(False, "--explain-score"),
    json_output: bool = typer.Option(False, "--json", hidden=True),
) -> None:
    """Retrieve bounded, ranked active memories for a task."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        _config, store = _load_from_root(state.root)
        memories = store.all_memories()
        contents = {memory.id: store.read_content(memory.id) for memory in memories}
        evidence_texts = {
            memory.id: store.read_evidence(memory.id) for memory in memories
        }
        ranked = recall_memories(
            state.root,
            memories,
            contents,
            task=query,
            paths=paths,
            symbols=symbols,
            commands=commands,
            workflows=workflows,
            evidence_texts=evidence_texts,
        )
        selection = select_recall_items(
            ranked,
            contents,
            max_items=max_items,
            budget_chars=budget_chars,
            explain_score=explain_score,
        )
        result = {
            "query": query,
            "paths": paths,
            "symbols": symbols,
            "commands": commands,
            "workflows": workflows,
            "count": len(selection.items),
            "max_items": max_items,
            "budget_chars": budget_chars,
            "used_chars": selection.used_chars,
            "truncated": selection.truncated,
            "explain_score": explain_score,
            "items": [
                {
                    **item.memory.to_dict(),
                    "content": contents.get(item.memory.id, ""),
                    "score": item.score,
                    "reasons": list(item.reasons) if explain_score else [],
                    "freshness": item.freshness,
                    "evidence_strength": item.evidence_strength,
                }
                for item in selection.items
            ],
        }
        emit_success(
            state,
            "recall",
            result=result,
            human_output=selection.rendered_text or "No relevant memories found.",
        )
    except Exception as exc:
        _handle_error(exc, state)


@app.command("ingest")
def ingest(
    ctx: typer.Context,
    file: Path | None = typer.Option(None, "--file"),
    stdin: bool = typer.Option(False, "--stdin"),
    current: bool = typer.Option(False, "--current"),
    format: str | None = typer.Option(None, "--format"),
    source: str | None = typer.Option(None, "--source"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Store a sanitized session as immutable run evidence."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        if file is None and not stdin and not current:
            raise MemoryledgerError(
                "MISSING_INPUT", "provide --file, --stdin, or --current"
            )
        if sum((file is not None, stdin, current)) > 1:
            raise MemoryledgerError(
                "INVALID_INPUT", "choose exactly one of --file, --stdin, or --current"
            )

        if current:
            result = _ingest_current_run(
                state.root, format_override=format, source=source
            )
        else:
            if stdin:
                payload = sys.stdin.read(MAX_INGEST_BYTES + 1).encode()
            else:
                assert file is not None
                payload = _read_ingest_file(file)
            _config, memory_store = _load_from_root(state.root)
            experience_store = ExperienceStore(memory_store.config.storage_dir)
            result = ingest_session_payload(
                experience_store,
                payload,
                format=format or "auto",
                source=source,
            )
        receipt = result.to_dict()
        emit_success(
            state,
            "ingest",
            result=receipt,
            human_output=f"{result.run.id}: {'duplicate' if result.duplicate else 'ingested'}",
            events=(
                {
                    "type": "run.ingested",
                    "run_id": result.run.id,
                    "duplicate": result.duplicate,
                },
            ),
        )
    except Exception as exc:
        _handle_error(exc, state)


@dream_app.command("prepare")
def dream_prepare(
    ctx: typer.Context,
    run_ids: list[str] = typer.Option([], "--run"),
    latest: int | None = typer.Option(None, "--latest"),
    task: str = typer.Option("", "--task"),
    paths: list[str] = typer.Option([], "--path"),
    budget_chars: int = typer.Option(DEFAULT_DREAM_BUDGET_CHARS, "--budget-chars"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Prepare a bounded, read-only bundle for agent-driven memory consolidation."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        _config, memory_store = _load_from_root(state.root)
        bundle = prepare_dream_bundle(
            state.root,
            ExperienceStore(memory_store.config.storage_dir),
            memory_store,
            run_ids=run_ids,
            latest=latest,
            task=task,
            paths=paths,
            budget_chars=budget_chars,
        )
        data = bundle.to_dict()
        human_output = (
            f"Prepared {len(bundle.run_ids)} runs, {len(bundle.events)} events, "
            f"and {len(bundle.relevant_memories)} memories "
            f"({bundle.used_chars}/{bundle.budget_chars} characters)."
        )
        emit_success(state, "dream prepare", result=data, human_output=human_output)
    except Exception as exc:
        _handle_error(exc, state)


@dream_app.command("apply")
def dream_apply(
    ctx: typer.Context,
    proposal_file: Path | None = typer.Option(None, "--file"),
    stdin: bool = typer.Option(False, "--stdin"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Validate and apply a dream proposal batch as candidate memories."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        if sum((proposal_file is not None, stdin)) != 1:
            raise MemoryledgerError(
                "INPUT_REQUIRED", "Provide exactly one of --file or --stdin"
            )
        if proposal_file is None:
            proposal_text = sys.stdin.read(MAX_DREAM_PROPOSAL_BYTES + 1)
            proposal_bytes = proposal_text.encode("utf-8")
        else:
            with proposal_file.open("rb") as handle:
                proposal_bytes = handle.read(MAX_DREAM_PROPOSAL_BYTES + 1)
        if len(proposal_bytes) > MAX_DREAM_PROPOSAL_BYTES:
            raise MemoryledgerError(
                "DREAM_PROPOSAL_TOO_LARGE",
                f"proposal input exceeds {MAX_DREAM_PROPOSAL_BYTES} bytes",
            )
        try:
            payload = json.loads(proposal_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise MemoryledgerError(
                "INVALID_DREAM_PROPOSALS", "proposal input must be valid UTF-8 JSON"
            ) from exc

        _config, memory_store = _load_from_root(state.root)
        result = apply_dream_proposals(
            payload,
            state.root,
            ExperienceStore(memory_store.config.storage_dir),
            memory_store,
        )
        data = result.to_dict()
        created = sum(outcome["action"] == "created" for outcome in result.outcomes)
        reused = len(result.outcomes) - created
        emit_success(
            state,
            "dream apply",
            result=data,
            human_output=(
                f"Created {created} candidate memories and reused {reused} "
                f"for dream {result.receipt.id}."
            ),
        )
    except Exception as exc:
        _handle_error(exc, state)


@run_app.command("list")
def run_list(
    ctx: typer.Context,
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """List persisted session runs in stable ID order."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        _config, memory_store = _load_from_root(state.root)
        runs = ExperienceStore(memory_store.config.storage_dir).list_runs()
        result = {"count": len(runs), "runs": [run.to_dict() for run in runs]}
        human_output = (
            "\n".join(f"{run.id} {run.source} events={run.event_count}" for run in runs)
            or "No runs found."
        )
        emit_success(state, "run list", result=result, human_output=human_output)
    except Exception as exc:
        _handle_error(exc, state)


@run_app.command("show")
def run_show(
    ctx: typer.Context,
    run_id: str = typer.Argument(...),
    event_id: str | None = typer.Option(None, "--event"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Show a run or the exact event cited by a run evidence reference."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        _config, memory_store = _load_from_root(state.root)
        run, events = ExperienceStore(memory_store.config.storage_dir).read_run(run_id)
        if event_id is None:
            result = {
                "run": run.to_dict(),
                "events": [event.to_dict() for event in events],
            }
            human_lines = [
                f"{run.id} {run.source} events={run.event_count} imported_at={run.imported_at}"
            ]
            for event in events:
                human_lines.append(
                    f"{event.id} {event.kind} {event.role} {event.timestamp}"
                )
                if event.text:
                    human_lines.append(event.text)
        else:
            selected_event = next(
                (event for event in events if event.id == event_id), None
            )
            if selected_event is None:
                raise MemoryledgerError(
                    "RUN_EVENT_NOT_FOUND",
                    f"Event {event_id} was not found in run {run_id}",
                )
            result = {"run": run.to_dict(), "event": selected_event.to_dict()}
            human_lines = [
                f"{run.id} {run.source} events={run.event_count}",
                f"{selected_event.id} {selected_event.kind} {selected_event.role} {selected_event.timestamp}",
            ]
            if selected_event.text:
                human_lines.append(selected_event.text)
        emit_success(
            state,
            "run show",
            result=result,
            human_output="\n".join(human_lines),
        )
    except Exception as exc:
        _handle_error(exc, state)


@run_app.command("verify")
def run_verify(
    ctx: typer.Context,
    run_id: str = typer.Argument(...),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Verify stored run and event integrity without changing memories."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        _config, memory_store = _load_from_root(state.root)
        result = ExperienceStore(memory_store.config.storage_dir).verify_run(run_id)
        ok = result["ok"] is True
        emit_success(
            state,
            "run verify",
            result=result,
            human_output=f"{run_id}: {'ok' if ok else 'issues found'}",
        )
        if not ok:
            raise typer.Exit(1)
    except Exception as exc:
        _handle_error(exc, state)


@handoff_app.command("create")
def handoff_create(
    ctx: typer.Context,
    task: str = typer.Option(..., "--task"),
    text: str | None = typer.Option(None, "--text"),
    file: Path | None = typer.Option(None, "--file"),
    stdin: bool = typer.Option(False, "--stdin"),
    json_output: bool = typer.Option(False, "--json", hidden=True),
) -> None:
    """Create short-lived task state separate from durable memories."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        body = (
            f"## Objective\n\n{task}"
            if text is None and file is None and not stdin
            else _read_input(text, file, stdin)
        )
        config, _store = _load_from_root(state.root)
        handoff = create_handoff(config, task, body)
        emit_success(
            state,
            "handoff create",
            result=handoff.to_dict(),
            human_output=f"{handoff.id}: {handoff.status} {handoff.task}",
        )
    except Exception as exc:
        _handle_error(exc, state)


@handoff_app.command("show")
def handoff_show(
    ctx: typer.Context,
    handoff_id: str | None = typer.Argument(None),
    json_output: bool = typer.Option(False, "--json", hidden=True),
) -> None:
    """Show a handoff, defaulting to the latest active handoff."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        config, _store = _load_from_root(state.root)
        handoff = show_handoff(config, handoff_id)
        emit_success(
            state,
            "handoff show",
            result=handoff.to_dict(),
            human_output=f"{handoff.id}: {handoff.status} {handoff.task}\n{handoff.body.rstrip()}",
        )
    except Exception as exc:
        _handle_error(exc, state)


@handoff_app.command("close")
def handoff_close(
    ctx: typer.Context,
    handoff_id: str = typer.Argument(...),
    json_output: bool = typer.Option(False, "--json", hidden=True),
) -> None:
    """Close a handoff while preserving its historical record."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        config, _store = _load_from_root(state.root)
        handoff = close_handoff(config, handoff_id)
        emit_success(
            state,
            "handoff close",
            result=handoff.to_dict(),
            human_output=f"{handoff.id}: {handoff.status}",
        )
    except Exception as exc:
        _handle_error(exc, state)


@app.command()
def supersede(
    ctx: typer.Context,
    old_id: str = typer.Argument(...),
    replacement_id: str = typer.Option(..., "--by"),
    reason: str = typer.Option(..., "--reason"),
    json_output: bool = typer.Option(False, "--json", hidden=True),
) -> None:
    """Record an accepted memory as the replacement for an older claim."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        _config, store = _load_from_root(state.root)
        old, replacement = store.supersede(old_id, replacement_id, reason)
        emit_success(
            state,
            "supersede",
            result={
                "superseded_id": old.id,
                "replacement_id": replacement.id,
                "superseded_validity_status": old.validity_status,
                "replacement_validity_status": replacement.validity_status,
            },
            human_output=f"{old.id} superseded by {replacement.id}",
        )
    except Exception as exc:
        _handle_error(exc, state)


@app.command()
def verify(
    ctx: typer.Context,
    memory_id: str | None = typer.Argument(None),
    json_output: bool = typer.Option(False, "--json", hidden=True),
) -> None:
    """Check memory freshness anchors without modifying canonical state."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        _config, store = _load_from_root(state.root)
        result = verify_memories(state.root, store.all_memories(), memory_id)
        emit_success(
            state,
            "verify",
            result=result.to_dict(),
            human_output=result.human_output(),
        )
        if not result.ok:
            raise typer.Exit(1)
    except Exception as exc:
        _handle_error(exc, state)


@app.command()
def info(
    ctx: typer.Context,
    paths_only: bool = False,
    no_content: bool = False,
    json_output: bool = typer.Option(False, "--json", hidden=True),
) -> None:
    """Show the project, storage, and Ledgercore inventory."""
    state = get_state(ctx)
    if json_output:
        state = CommonCLIState(
            tool=state.tool, root=state.root, json_output=True, warnings=state.warnings
        )
    try:
        config, _store = _load_from_root(state.root)
        discovery = discover_storage(state.root)
        result = {
            "config": str(config.config_path),
            "root": str(config.root),
            "storage": str(config.storage_dir),
            "layout": discovery.status,
            "project_uuid": config.project_uuid,
            "project_name": config.project_name,
        }
        human = "\n".join(f"{k}: {v}" for k, v in result.items())
        emit_success(state, "info", result=result, human_output=human)
    except Exception as exc:
        _handle_error(exc, state)


@storage_app.command("where")
def storage_where(ctx: typer.Context) -> None:
    """Show resolved project, config, data, and artifact locations."""
    state = get_state(ctx)
    try:
        discovery = discover_storage(state.root)
        result = {
            "status": discovery.status,
            "project_root": str(discovery.project_root),
            "manifest": str(discovery.canonical_manifest)
            if discovery.canonical_manifest
            else None,
            "config": str(discovery.canonical_config)
            if discovery.canonical_config
            else None,
            "data": str(discovery.canonical_data)
            if discovery.canonical_data
            else str(discovery.legacy_data)
            if discovery.legacy_data
            else None,
            "legacy_config": str(discovery.legacy_config)
            if discovery.legacy_config
            else None,
        }
        human = "\n".join(f"{k}: {v}" for k, v in result.items())
        emit_success(state, "storage where", result=result, human_output=human)
    except Exception as exc:
        _handle_error(exc, state)


@storage_app.command("verify", hidden=True)
@storage_app.command("validate")
def storage_verify(
    ctx: typer.Context,
    strict: bool = typer.Option(False, "--strict"),
) -> None:
    """Validate storage layout and bindings (read-only)."""
    state = get_state(ctx)
    try:
        discovery = discover_storage(state.root)
        ok = discovery.status in {"canonical", "legacy", "uninitialized"}
        validation_details = {}
        if discovery.status == "canonical" and strict:
            try:
                from ledgercore import read_ledger_manifest
                from ledgercore.config import locate_ledger_project
                from ledgercore.layout import resolve_ledger_layout
                from ledgercore.storage_binding import validate_ledger_layout_storage

                locator = locate_ledger_project(state.root)
                if locator and locator.manifest_path.exists():
                    manifest = read_ledger_manifest(locator.manifest_path)
                    layout = resolve_ledger_layout(locator, manifest, "memoryledger")
                    report = validate_ledger_layout_storage(layout)
                    validation_details = {
                        "mounts_checked": len(report.results)
                        if hasattr(report, "results")
                        else 0,
                        "valid": report.ok if hasattr(report, "ok") else True,
                    }
                    if hasattr(report, "ok") and not report.ok:
                        ok = False
            except Exception as e:
                validation_details["error"] = str(e)
                ok = False
        result = {
            "ok": ok,
            "status": discovery.status,
            "strict": strict,
            **validation_details,
        }
        human = "ok" if ok else f"invalid: {discovery.status}"
        emit_success(state, "storage validate", result=result, human_output=human)
        if not ok:
            raise typer.Exit(1)
    except Exception as exc:
        _handle_error(exc, state)


@storage_app.command("migrate", hidden=True)
def storage_migrate(
    dry_run: bool = typer.Option(False, "--dry-run"),
    plan_file: Path | None = typer.Option(None, "--plan-file"),
    adopt_project_uuid: bool = typer.Option(False, "--adopt-project-uuid"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    try:
        plan = build_plan(adopt_project_uuid=adopt_project_uuid)
        saved = write_plan(plan, plan_file)
        data = plan.to_dict()
        data["plan_file"] = str(saved)
        if not dry_run:
            data.update(apply_plan(plan, adopt_project_uuid=adopt_project_uuid))
        if json_output:
            _json(data)
        else:
            typer.echo(f"Migration: {plan.migration_id}")
            typer.echo("Source layout: legacy")
            typer.echo(f"Legacy data: {plan.source_data}")
            typer.echo(f"Target data: {plan.target_data}")
            typer.echo(f"Version: {plan.target_version}")
            typer.echo(f"Next memory: {plan.next_memory_number:04d}")
            typer.echo("Activation: manifest update last")
            if not dry_run:
                typer.echo("Phase: complete")
    except Exception as exc:
        _handle_error(exc)


@storage_app.command("recover", hidden=True)
def storage_recover(
    journal: Path = typer.Option(..., "--journal"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    try:
        plan = build_plan()
        if (
            journal
            != plan.root / ".ledger" / "migrations" / f"{plan.migration_id}.toml"
        ):
            raise MemoryledgerError(
                "STORAGE_MIGRATION_CONFLICT",
                "journal does not match the deterministic migration plan",
            )
        data = recover_plan(plan)
        _json(data) if json_output else typer.echo(
            f"{data['migration_id']}: {data['phase']}"
        )
    except Exception as exc:
        _handle_error(exc)


@storage_app.command("cleanup-legacy", hidden=True)
def storage_cleanup_legacy(
    yes: bool = typer.Option(False, "--yes"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    discard_rendered: bool = typer.Option(False, "--discard-rendered"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    try:
        plan = build_plan()
        data = cleanup_legacy(
            plan, confirm=yes and not dry_run, discard_rendered=discard_rendered
        )
        removals = data.get("remove", [])
        _json(data) if json_output else typer.echo(
            "\n".join(str(item) for item in removals)
            if isinstance(removals, list)
            else ""
        )
    except Exception as exc:
        _handle_error(exc)


@memory_app.command("create")
def memory_create(
    ctx: typer.Context,
    kind: str = typer.Option(..., "--kind"),
    title: str = typer.Option(..., "--title"),
    text: str | None = typer.Option(None, "--text"),
    file: Path | None = typer.Option(None, "--file"),
    stdin: bool = typer.Option(False, "--stdin"),
    evidence: str = typer.Option("", "--evidence"),
    scope: str = typer.Option("global", "--scope"),
    scope_path: str = typer.Option("", "--scope-path"),
    render_target: str = typer.Option("root_agents", "--render-target"),
    section: str = typer.Option("", "--section"),
) -> None:
    """Create a candidate memory record."""
    state = get_state(ctx)
    try:
        kind = _validate_choice("kind", kind, KINDS)
        scope = _validate_choice("scope", scope, SCOPES)
        render_target = _validate_choice("render_target", render_target, RENDER_TARGETS)
        config, store = _load_from_root(state.root)
        validate_scope_path(config.root, scope_path)
        content = _read_input(text, file, stdin)
        memory = store.create(
            kind,
            title,
            content,
            evidence,
            scope,
            scope_path,
            render_target,
            section=section,
        )
        emit_success(
            state,
            "memory create",
            result={
                "memory_id": memory.id,
                "status": memory.status,
                "version": memory.version,
            },
            human_output=memory.id,
        )
    except Exception as exc:
        _handle_error(exc, state)


@memory_app.command("list")
def memory_list(
    kind: str | None = typer.Option(None, "--kind"),
    status: str | None = typer.Option(None, "--status"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """List memory records with optional kind and status filters."""
    try:
        _config, store = _load()
        items = [
            m
            for m in store.all_memories()
            if (kind is None or m.kind == kind)
            and (status is None or m.status == status)
        ]
        if json_output:
            _json({"memories": [m.to_dict() for m in items]})
        else:
            for m in items:
                typer.echo(f"{m.id} {m.status} {m.kind} {m.title}")
    except Exception as exc:
        _handle_error(exc)


@memory_app.command("show")
def memory_show(
    ctx: typer.Context,
    memory_id: str,
    content: bool = False,
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Show one memory record and optionally its body."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        _config, store = _load_from_root(state.root)
        memory = store.get(memory_id)
        body = store.read_content(memory_id)
        if state.json_output:
            data = memory.to_dict()
            if content:
                data["content"] = body
            emit_success(state, "memory show", result=data)
        else:
            typer.echo(f"{memory.id} {memory.status} {memory.kind} {memory.title}")
            if content:
                typer.echo(body.rstrip())
    except Exception as exc:
        _handle_error(exc, state)


@memory_app.command("status", hidden=True)
def memory_status(
    memory_id: str,
    status: str,
    reason: str = typer.Option(..., "--reason"),
    reviewer: str = typer.Option("agent", "--reviewer"),
) -> None:
    try:
        _config, store = _load()
        memory = transition(store, memory_id, status, reason, reviewer)
        typer.echo(f"{memory.id} {memory.status}")
    except Exception as exc:
        _handle_error(exc)


@memory_app.command("edit", hidden=True)
def memory_edit(
    memory_id: str,
    reason: str = typer.Option(..., "--reason"),
    text: str | None = typer.Option(None, "--text"),
    file: Path | None = typer.Option(None, "--file"),
    stdin: bool = typer.Option(False, "--stdin"),
    section: str | None = typer.Option(None, "--section"),
) -> None:
    try:
        _config, store = _load()
        memory = store.update_content(
            memory_id, _read_input(text, file, stdin), reason, section=section
        )
        typer.echo(f"{memory.id} v{memory.version:04d}")
    except Exception as exc:
        _handle_error(exc)


@memory_app.command("append")
def memory_append(
    ctx: typer.Context,
    memory_id: str,
    reason: str = typer.Option(..., "--reason"),
    text: str | None = typer.Option(None, "--text"),
    file: Path | None = typer.Option(None, "--file"),
    stdin: bool = typer.Option(False, "--stdin"),
) -> None:
    """Append content to an existing memory record."""
    state = get_state(ctx)
    try:
        _config, store = _load_from_root(state.root)
        memory = store.update_content(
            memory_id, _read_input(text, file, stdin), reason, append=True
        )
        emit_success(
            state,
            "memory append",
            result={"memory_id": memory.id, "version": memory.version},
            human_output=f"{memory.id} v{memory.version:04d}",
        )
    except Exception as exc:
        _handle_error(exc, state)


@memory_app.command("validate")
def memory_validate(
    memory_id: str, json_output: bool = typer.Option(False, "--json")
) -> None:
    """Validate one memory against storage and content guardrails."""
    try:
        _config, store = _load()
        memory = store.get(memory_id)
        validate_memory(
            memory,
            store.read_content(memory_id),
            store.read_evidence(memory_id),
            store.config.root,
        )
        if json_output:
            _json({"ok": True, "memory_id": memory_id})
        else:
            typer.echo("ok")
    except Exception as exc:
        _handle_error(exc)


@memory_app.command("versions", hidden=True)
def memory_versions(
    memory_id: str, json_output: bool = typer.Option(False, "--json")
) -> None:
    try:
        _config, store = _load()
        versions = sorted(
            p.stem for p in (store.memory_dir(memory_id) / "versions").glob("v*.yaml")
        )
        if json_output:
            _json({"versions": versions})
        else:
            typer.echo("\n".join(versions))
    except Exception as exc:
        _handle_error(exc)


@memory_app.command("diff", hidden=True)
def memory_diff(
    memory_id: str,
    from_version: str = typer.Option(..., "--from"),
    to: str = typer.Option(..., "--to"),
) -> None:
    try:
        _config, store = _load()
        base = store.memory_dir(memory_id) / "versions"
        a = (base / f"{from_version}.md").read_text().splitlines()
        b = (base / f"{to}.md").read_text().splitlines()
        typer.echo("\n".join(difflib.unified_diff(a, b, from_version, to)))
    except Exception as exc:
        _handle_error(exc)


@evidence_app.command("list")
def evidence_list(
    memory_id: str, json_output: bool = typer.Option(False, "--json")
) -> None:
    """List evidence references attached to a memory."""
    try:
        _config, store = _load()
        refs = [ref.to_dict() for ref in store.get(memory_id).evidence_refs]
        if json_output:
            _json({"memory_id": memory_id, "evidence": refs})
        else:
            for ref in refs:
                typer.echo(f"{ref['kind']} {ref['title']} {ref['uri']}")
    except Exception as exc:
        _handle_error(exc)


@evidence_app.command("add")
def evidence_add(
    memory_id: str,
    kind: str = typer.Option(..., "--kind"),
    title: str = typer.Option(..., "--title"),
    uri: str = typer.Option(..., "--uri"),
    reason: str = typer.Option(..., "--reason"),
    excerpt: str = typer.Option("", "--excerpt"),
    line_start: int | None = typer.Option(None, "--line-start"),
    line_end: int | None = typer.Option(None, "--line-end"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Add a reviewed evidence reference to a memory."""
    try:
        if kind not in EVIDENCE_KINDS:
            raise MemoryledgerError("INVALID_EVIDENCE_KIND", kind)
        _config, store = _load()
        memory = store.add_evidence(
            memory_id,
            EvidenceRef(
                kind=kind,
                title=title,
                uri=uri,
                excerpt=excerpt,
                line_start=line_start,
                line_end=line_end,
            ),
            reason,
        )
        data = {"memory_id": memory.id, "version": memory.version}
        _json(data) if json_output else typer.echo(f"{memory.id} v{memory.version:04d}")
    except Exception as exc:
        _handle_error(exc)


@review_app.command("list")
def review_list(json_output: bool = typer.Option(False, "--json")) -> None:
    """List candidate memories awaiting review."""
    return memory_list(status="candidate", json_output=json_output)


def _review_bulk(
    status: str, reason: str, reviewer: str, state: CommonCLIState
) -> list[str]:
    if not reason.strip():
        raise MemoryledgerError("MISSING_REASON", "bulk review requires --reason")
    _config, store = _load_from_root(state.root)
    changed: list[str] = []
    for memory in store.all_memories():
        if memory.status != "candidate":
            continue
        transition(store, memory.id, status, reason, reviewer)
        changed.append(memory.id)
    return changed


@review_app.command("accept")
def review_accept(
    ctx: typer.Context,
    memory_id: str | None = typer.Argument(None),
    all_candidates: bool = typer.Option(False, "--all"),
    reason: str = typer.Option(..., "--reason"),
    reviewer: str = typer.Option("agent", "--reviewer"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Accept one candidate or all candidates with a reason."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        if all_candidates:
            changed = _review_bulk("accepted", reason, reviewer, state)
            emit_success(
                state,
                "review accept",
                result={"accepted": changed},
                human_output="\n".join(changed),
            )
            return
        if memory_id is None:
            raise MemoryledgerError(
                "MISSING_MEMORY_ID", "memory id is required unless --all is used"
            )
        _config, store = _load_from_root(state.root)
        memory = transition(store, memory_id, "accepted", reason, reviewer)
        emit_success(
            state,
            "review accept",
            result={
                "memory_id": memory.id,
                "status": memory.status,
                "version": memory.version,
            },
            human_output=memory.id,
        )
    except Exception as exc:
        _handle_error(exc, state)


@review_app.command("reject")
def review_reject(
    ctx: typer.Context,
    memory_id: str | None = typer.Argument(None),
    all_candidates: bool = typer.Option(False, "--all"),
    reason: str = typer.Option(..., "--reason"),
    reviewer: str = typer.Option("agent", "--reviewer"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Reject one candidate or all candidates with a reason."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        if all_candidates:
            changed = _review_bulk("rejected", reason, reviewer, state)
            emit_success(
                state,
                "review reject",
                result={"rejected": changed},
                human_output="\n".join(changed),
            )
            return
        if memory_id is None:
            raise MemoryledgerError(
                "MISSING_MEMORY_ID", "memory id is required unless --all is used"
            )
        _config, store = _load_from_root(state.root)
        memory = transition(store, memory_id, "rejected", reason, reviewer)
        emit_success(
            state,
            "review reject",
            result={
                "memory_id": memory.id,
                "status": memory.status,
                "version": memory.version,
            },
            human_output=memory.id,
        )
    except Exception as exc:
        _handle_error(exc, state)


@review_app.command("archive", hidden=True)
def review_archive(
    memory_id: str,
    reason: str = typer.Option(..., "--reason"),
    reviewer: str = typer.Option("agent", "--reviewer"),
) -> None:
    memory_status(memory_id, "archived", reason, reviewer)


@app.command(hidden=True)
def render(
    out: Path | None = None,
    print_output: bool = typer.Option(False, "--print"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    try:
        workspace = resolve_workspace()
        config = workspace_as_compat_config(workspace)
        result = render_all(config)
        if print_output:
            typer.echo(result.root_text, nl=False)
            written: list[Path] = []
        else:
            ensure_artifacts(workspace)
            written = write_rendered(config, result, out)
        if json_output:
            _json(
                {
                    "root": str(written[0]),
                    "linked_docs": sorted(result.linked_docs),
                    "nested_docs": sorted(result.nested_docs),
                }
            )
    except Exception as exc:
        _handle_error(exc)


@app.command()
def export(
    ctx: typer.Context,
    out: Path | None = None,
    json_output: bool = typer.Option(False, "--json"),
    backup: bool = False,
    include_nested: bool = False,
) -> None:
    """Export generated artifacts to configured user/workspace destinations."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        config, _store = _load_from_root(state.root)
        result = render_all(config)
        written = export_rendered(config, result, out, backup, include_nested)
        emit_success(
            state,
            "export",
            result={"written": [str(p) for p in written]},
            human_output="\n".join(str(path) for path in written),
        )
    except Exception as exc:
        _handle_error(exc, state)


@app.command()
def finalize(
    ctx: typer.Context,
    accept_all: bool = typer.Option(False, "--accept-all", "--accept-candidates"),
    reason: str = typer.Option("", "--reason"),
    render_step: bool = typer.Option(True, "--render/--no-render"),
    export_step: bool = typer.Option(False, "--export/--no-export"),
    json_output: bool = typer.Option(False, "--json"),
    backup: bool = False,
    include_nested: bool = False,
    out: Path | None = None,
) -> None:
    """Accept candidates, build artifacts, and optionally export them."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        config, store = _load_from_root(state.root)
        accepted: list[str] = []
        steps: list[str] = []
        if accept_all:
            if not reason.strip():
                raise MemoryledgerError(
                    "MISSING_REASON", "finalize acceptance requires --reason"
                )
            for memory in store.all_memories():
                if memory.status == "candidate":
                    transition(store, memory.id, "accepted", reason)
                    accepted.append(memory.id)
            steps.append("accept")
        rendered: list[str] = []
        exported: list[str] = []
        if render_step or export_step:
            result = render_all(config)
        if render_step:
            ensure_artifacts(resolve_workspace(state.root))
            rendered = [str(path) for path in write_rendered(config, result, out)]
            steps.append("render")
        if export_step:
            exported = [
                str(path)
                for path in export_rendered(config, result, out, backup, include_nested)
            ]
            steps.append("export")
        data = {
            "accepted": accepted,
            "rendered": rendered,
            "exported": exported,
            "steps": steps,
        }
        human = "\n".join(
            str(value)
            for key in ("accepted", "rendered", "exported")
            for value in data[key]
        )
        emit_success(state, "finalize", result=data, human_output=human)
    except Exception as exc:
        _handle_error(exc, state)


@migrate_app.command("storage-v2", hidden=True)
def migrate_storage_v2(
    plan: bool = typer.Option(False, "--plan"),
    apply: bool = typer.Option(False, "--apply"),
    backup: bool = False,
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    try:
        if plan == apply:
            raise MemoryledgerError(
                "INVALID_ARGUMENT", "choose exactly one of --plan or --apply"
            )
        _config, store = _load()
        data = (
            store.storage_v2_plan() if plan else store.migrate_storage_v2(backup=backup)
        )
        if json_output:
            _json(data)
        else:
            paths = data.get("changed" if apply else "create", [])
            for path in paths if isinstance(paths, list) else []:
                typer.echo(str(path))
    except Exception as exc:
        _handle_error(exc)


@migrate_app.command("linked-docs-dir", hidden=True)
def migrate_linked_docs_dir(
    from_dir: str = typer.Option("docs/agents", "--from"),
    to_dir: str = typer.Option("agent_docs", "--to"),
    plan: bool = typer.Option(False, "--plan"),
    apply: bool = typer.Option(False, "--apply"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    try:
        if plan == apply:
            raise MemoryledgerError(
                "INVALID_ARGUMENT", "choose exactly one of --plan or --apply"
            )
        config, _store = _load()
        data = linked_docs_dir_migration(config, from_dir, to_dir, apply=apply)
        if json_output:
            _json(data)
        else:
            moved = data["move"]
            for path in moved if isinstance(moved, list) else []:
                typer.echo(str(path))
    except Exception as exc:
        _handle_error(exc)


@agents_app.command("plan")
def agents_plan(
    ctx: typer.Context, json_output: bool = typer.Option(False, "--json", hidden=True)
) -> None:
    """Print the canonical agent workflow commands."""
    data = {
        "commands": [
            "memoryledger preview --output -",
            "memoryledger build",
            "memoryledger export --output AGENTS.md",
        ]
    }
    state = state_with_local_json(get_state(ctx), json_output)
    emit_success(
        state,
        "agents plan",
        result=data,
        human_output=(
            "memoryledger preview --output -\nmemoryledger build\n"
            "memoryledger export --output AGENTS.md"
        ),
    )


@agents_app.command("adapter")
def agents_adapter(
    ctx: typer.Context,
    output: Path = typer.Option(Path("AGENTS.md"), "--output"),
    print_output: bool = typer.Option(False, "--print"),
    json_output: bool = typer.Option(False, "--json", hidden=True),
) -> None:
    """Print or safely export minimal AGENTS.md instructions."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        config, _store = _load_from_root(state.root)
        text = render_agents_md()
        validate_generated_text(text, config.render.max_root_agents_chars)
        if print_output:
            result = {"path": None, "text": text, "mutated": False}
            human_output = text
        else:
            path = export_agents_md(
                config.root, output, config.render.max_root_agents_chars
            )
            result = {"path": str(path), "text": text, "mutated": True}
            human_output = f"Wrote {path}"
        emit_success(state, "agents adapter", result=result, human_output=human_output)
    except Exception as exc:
        _handle_error(exc, state)


@agents_app.command("render", hidden=True)
def agents_render(
    ctx: typer.Context, json_output: bool = typer.Option(False, "--json", hidden=True)
) -> None:
    render(json_output=json_output)


@agents_app.command("export", hidden=True)
def agents_export(
    ctx: typer.Context, json_output: bool = typer.Option(False, "--json", hidden=True)
) -> None:
    export(ctx, json_output=json_output)


@agents_app.command("adopt")
def agents_adopt(
    ctx: typer.Context,
    target: Path = typer.Argument(Path("AGENTS.md")),
    apply: bool = typer.Option(False, "--apply"),
    backup: bool = typer.Option(False, "--backup"),
    accept: bool = typer.Option(False, "--accept"),
    reason: str = typer.Option("", "--reason"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Preview or apply safe adoption of an existing AGENTS.md."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        config, store = _load_from_root(state.root)
        path = target if target.is_absolute() else config.root / target
        try:
            path.resolve().relative_to(config.root.resolve())
        except ValueError as exc:
            raise MemoryledgerError(
                "INVALID_ADOPTION_PATH", "adoption target must be in the workspace"
            ) from exc
        if accept and not reason.strip():
            raise MemoryledgerError(
                "MISSING_REASON", "--accept requires a review reason"
            )
        if not apply:
            data = adoption_plan(path, config.root)
        else:
            ids, backup_path = adopt(
                store, path, backup=backup, accept=accept, reason=reason
            )
            data = {
                "target": str(path),
                "candidates": ids,
                "backup": str(backup_path),
                "mutated": True,
            }
        emit_success(
            state,
            "agents adopt",
            result=data,
            human_output=(
                "\n".join(ids)
                if apply
                else "\n".join(
                    f"{proposal['kind']} {proposal['title']}"
                    for proposal in cast(
                        list[dict[str, object]], data.get("proposals", [])
                    )
                    if isinstance(proposal, dict)
                )
            ),
        )
    except Exception as exc:
        _handle_error(exc, state)


@schema_app.command("values")
def schema_values(
    ctx: typer.Context, json_output: bool = typer.Option(False, "--json", hidden=True)
) -> None:
    """Show supported enum values and aliases."""
    state = state_with_local_json(get_state(ctx), json_output)
    data = _schema_values()
    emit_success(
        state,
        "schema values",
        result=data,
        human_output="\n".join(
            f"{key}: {', '.join(values)}" for key, values in data.items()
        ),
    )


@agents_app.command("verify-adoption")
def agents_verify_adoption(
    ctx: typer.Context,
    source: Path = typer.Option(..., "--source"),
    json_output: bool = typer.Option(False, "--json", hidden=True),
) -> None:
    """Verify adopted memories against an AGENTS.md source."""
    state = state_with_local_json(get_state(ctx), json_output)
    try:
        config, store = _load_from_root(state.root)
        path = source if source.is_absolute() else config.root / source
        data = verify_adoption(store, path)
        missing = data["missing_headings"]
        human = "ok" if data["ok"] else "failed"
        if isinstance(missing, list) and missing:
            human += "\nmissing headings: " + ", ".join(str(item) for item in missing)
        emit_success(state, "agents verify-adoption", result=data, human_output=human)
        if not data["ok"]:
            raise typer.Exit(1)
    except typer.Exit:
        raise
    except Exception as exc:
        _handle_error(exc, state)


@templates_app.command("list")
def templates_list(json_output: bool = typer.Option(False, "--json")) -> None:
    """List configured global templates."""
    try:
        templates = load_global_config().templates
        data = [
            {"id": item.id, "version": item.version, "title": item.title}
            for item in templates
        ]
        if json_output:
            _json({"templates": data})
        else:
            for item in data:
                typer.echo(f"{item['id']} {item['version']} {item['title']}")
    except Exception as exc:
        _handle_error(exc)


@templates_app.command("show")
def templates_show(
    template_id: str, json_output: bool = typer.Option(False, "--json")
) -> None:
    """Show one configured template."""
    try:
        template = find_template(load_global_config(), template_id)
        data = {
            "id": template.id,
            "version": template.version,
            "title": template.title,
            "kind": template.kind,
            "content": template_content(template),
        }
        _json(data) if json_output else typer.echo(data["content"], nl=False)
    except Exception as exc:
        _handle_error(exc)


def _template_apply(
    template_id: str,
    json_output: bool,
    *,
    accept: bool = False,
    reason: str = "",
) -> None:
    config, store = _load()
    if config.template_policy.ids and template_id not in config.template_policy.ids:
        raise MemoryledgerError("TEMPLATE_NOT_ENABLED", template_id)
    if accept and not reason.strip():
        raise MemoryledgerError("MISSING_REASON", "--accept requires a review reason")
    template = find_template(load_global_config(), template_id)
    action, memory = apply_template(store, template)
    if accept and memory.status != "accepted":
        memory = transition(store, memory.id, "accepted", reason)
    data = {"action": action, "memory_id": memory.id, "status": memory.status}
    _json(data) if json_output else typer.echo(f"{action} {memory.id}")


@templates_app.command("apply")
def templates_apply(
    template_id: str,
    accept: bool = typer.Option(False, "--accept"),
    reason: str = typer.Option("", "--reason"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Apply a configured template to the project ledger."""
    try:
        _template_apply(template_id, json_output, accept=accept, reason=reason)
    except Exception as exc:
        _handle_error(exc)


@templates_app.command("sync")
def templates_sync(
    template_id: str,
    accept: bool = typer.Option(False, "--accept"),
    reason: str = typer.Option("", "--reason"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Synchronize a configured template with the project ledger."""
    try:
        _template_apply(template_id, json_output, accept=accept, reason=reason)
    except Exception as exc:
        _handle_error(exc)


@templates_app.command("remove")
def templates_remove(
    template_id: str,
    reason: str = typer.Option(..., "--reason"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Archive the memory created by a configured template."""
    try:
        _config, store = _load()
        memory = remove_template(store, template_id, reason)
        data = {"memory_id": memory.id, "status": memory.status}
        _json(data) if json_output else typer.echo(f"{memory.id} archived")
    except Exception as exc:
        _handle_error(exc)


@scan_app.command("scan")
def evidence_scan(
    apply_candidates: bool = typer.Option(False, "--apply-candidates"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Scan repository configuration for proposal-only evidence."""
    try:
        config, store = _load()
        proposals = scan_evidence(config.root)
        results = apply_scan(store, proposals) if apply_candidates else []
        data = {
            "proposals": [proposal.to_dict() for proposal in proposals],
            "applied": results,
        }
        if json_output:
            _json(data)
        elif apply_candidates:
            for result in results:
                typer.echo(f"{result['action']} {result['memory_id']}")
        else:
            for proposal in proposals:
                typer.echo(f"{proposal.path}:{proposal.line} {proposal.observed}")
    except Exception as exc:
        _handle_error(exc)


@import_app.command("text")
def import_text_cmd(
    text: str | None = typer.Option(None, "--text"),
    file: Path | None = typer.Option(None, "--file"),
    stdin: bool = typer.Option(False, "--stdin"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Import text as candidate memory records."""
    try:
        _config, store = _load()
        ids = intake_text(store, _read_input(text, file, stdin))
        _json({"candidates": ids}) if json_output else typer.echo("\n".join(ids))
    except Exception as exc:
        _handle_error(exc)


@import_app.command("run-html")
def import_run_html_cmd(
    file: Path = typer.Option(..., "--file"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Import candidate memories from a run HTML file."""
    try:
        _config, store = _load()
        ids = intake_run_html(store, file)
        _json({"candidates": ids}) if json_output else typer.echo("\n".join(ids))
    except Exception as exc:
        _handle_error(exc)


@import_app.command("current-run")
def import_current_run(
    ctx: typer.Context, json_output: bool = typer.Option(False, "--json")
) -> None:
    """Import the current run when the harness-neutral bridge is configured."""
    if not os.environ.get("MEMORYLEDGER_CURRENT_RUN_FILE"):
        data = {
            "ok": False,
            "unsupported": True,
            "message": "current-run import is not supported in this runtime",
        }
        _json(data) if json_output else typer.echo(data["message"])
        raise typer.Exit(2)

    state = state_with_local_json(get_state(ctx), json_output)
    try:
        result = _ingest_current_run(state.root)
        emit_success(
            state,
            "import current-run",
            result=result.to_dict(),
            human_output=f"{result.run.id}: {'duplicate' if result.duplicate else 'ingested'}",
            events=(
                {
                    "type": "run.ingested",
                    "run_id": result.run.id,
                    "duplicate": result.duplicate,
                },
            ),
        )
    except Exception as exc:
        _handle_error(exc, state)


# ── Canonical commands (Phase 4) ──────────────────────────────────────────


# ── Canonical commands (Phase 4) ──────────────────────────────────────────


# -- memory set-status (canonical; memory status is deprecated alias) --
@memory_app.command("set-status")
def memory_set_status(
    memory_id: str,
    status: str,
    reason: str = typer.Option(..., "--reason"),
    reviewer: str = typer.Option("agent", "--reviewer"),
) -> None:
    """Change the lifecycle status of one memory."""
    state = _get_state()
    try:
        _config, store = _load()
        from .review import transition

        memory = transition(store, memory_id, status, reason, reviewer)
        emit_success(
            state,
            "memory set-status",
            result={
                "memory_id": memory.id,
                "status": memory.status,
                "version": memory.version,
            },
            events=(
                {
                    "type": "memory.status_changed",
                    "memory_id": memory.id,
                    "status": status,
                },
            ),
        )
    except Exception as exc:
        _handle_error(exc)


@memory_app.command("set-validity")
def memory_set_validity(
    memory_id: str,
    status: str = typer.Option(..., "--status"),
    reason: str = typer.Option(..., "--reason"),
    reviewer: str = typer.Option("agent", "--reviewer"),
) -> None:
    """Change the truth-validity state of one memory."""
    state = _get_state()
    try:
        _config, store = _load()
        memory = store.update_validity(memory_id, status, reason, reviewer)
        emit_success(
            state,
            "memory set-validity",
            result={
                "memory_id": memory.id,
                "validity_status": memory.validity_status,
                "version": memory.version,
            },
            events=(
                {
                    "type": "memory.validity_changed",
                    "memory_id": memory.id,
                    "validity_status": memory.validity_status,
                },
            ),
        )
    except Exception as exc:
        _handle_error(exc)


# -- memory update (canonical; memory edit is deprecated alias) --
@memory_app.command("update")
def memory_update(
    ctx: typer.Context,
    memory_id: str,
    reason: str = typer.Option(..., "--reason"),
    text: str | None = typer.Option(None, "--text"),
    file: Path | None = typer.Option(None, "--file"),
    stdin: bool = typer.Option(False, "--stdin"),
    section: str | None = typer.Option(None, "--section"),
) -> None:
    """Replace the body of a memory record."""
    state = get_state(ctx)
    try:
        _config, store = _load_from_root(state.root)
        memory = store.update_content(
            memory_id, _read_input(text, file, stdin), reason, section=section
        )
        emit_success(
            state,
            "memory update",
            result={"memory_id": memory.id, "version": memory.version},
        )
    except Exception as exc:
        _handle_error(exc, state)


# -- memory archive --
@memory_app.command("archive")
def memory_archive(
    ctx: typer.Context,
    memory_id: str,
    reason: str = typer.Option(..., "--reason"),
    reviewer: str = typer.Option("agent", "--reviewer"),
) -> None:
    """Archive a memory record."""
    state = get_state(ctx)
    try:
        _config, store = _load_from_root(state.root)
        from .review import transition

        memory = transition(store, memory_id, "archived", reason, reviewer)
        emit_success(
            state,
            "memory archive",
            result={
                "memory_id": memory.id,
                "status": "archived",
                "version": memory.version,
            },
            events=(
                {
                    "type": "memory.status_changed",
                    "memory_id": memory.id,
                    "to": "archived",
                },
            ),
        )
    except Exception as exc:
        _handle_error(exc, state)


# -- preview (render without side effects) --
@app.command()
def preview(
    output: str = typer.Option("-", "--output", "-o"),
) -> None:
    """Render without modifying authoritative or derived state."""
    state = _get_state()
    try:
        from .project import resolve_workspace, workspace_as_compat_config
        from .render import render_all

        workspace = resolve_workspace(state.root)
        config = workspace_as_compat_config(workspace)
        result = render_all(config)
        if output == "-" and not state.json_output:
            typer.echo(result.root_text, nl=False)
        elif output != "-":
            out_path = Path(output)
            if not out_path.is_absolute():
                out_path = state.root / out_path
            out_path.write_text(result.root_text)
            if not state.json_output:
                typer.echo(str(out_path))
        # In JSON mode, return rendered structure info
        if state.json_output:
            emit_success(
                state,
                "preview",
                result={
                    "linked_docs": sorted(result.linked_docs),
                    "nested_docs": sorted(result.nested_docs),
                },
            )
    except Exception as exc:
        _handle_error(exc)


# -- build (materialize derived artifacts) --
@app.command()
def build(
    output: Path | None = typer.Option(None, "--output", "-o"),
) -> None:
    """Materialize deterministic derived artifacts in the artifacts mount."""
    state = _get_state()
    try:
        from .project import (
            ensure_artifacts,
            resolve_workspace,
            workspace_as_compat_config,
        )
        from .render import render_all, write_rendered

        workspace = resolve_workspace(state.root)
        config = workspace_as_compat_config(workspace)
        result = render_all(config)
        ensure_artifacts(workspace)
        written = write_rendered(config, result, output)
        emit_success(
            state,
            "build",
            result={
                "root": str(written[0]) if written else "",
                "linked_docs": sorted(result.linked_docs),
                "nested_docs": sorted(result.nested_docs),
            },
        )
    except Exception as exc:
        _handle_error(exc)


# -- commands --
@app.command()
def commands(ctx: typer.Context) -> None:
    """List all registered commands with metadata."""
    state = get_state(ctx)
    from .command_catalog import CATALOG

    emit_success(
        state,
        "commands",
        result={"commands": [entry.as_mapping() for entry in CATALOG.entries]},
        human_output=CATALOG.human_table(),
    )


# -- help --
@app.command()
def help(ctx: typer.Context, command: list[str] = typer.Argument(None)) -> None:
    """Show help for a command path."""
    state = get_state(ctx)
    if not command:
        # Show general help

        app.info.help = "Memoryledger: auditable long-term project memory ledger."
        # Just show the app help
        typer.echo(app.info.help)
        return
    # Show help for specific command
    cmd_path = " ".join(command)
    from .command_catalog import CATALOG

    resolved = CATALOG.resolve(cmd_path)
    if resolved:
        human = f"{resolved.path}: {resolved.summary}"
        emit_success(
            state,
            "help",
            result={"path": resolved.path, "summary": resolved.summary},
            human_output=human,
        )
    else:
        raise MemoryledgerError("NOT_FOUND", f"Command '{cmd_path}' not found.")


# -- next-action --
@app.command()
def next_action(ctx: typer.Context) -> None:
    """Return the recommended next workflow action."""
    state = get_state(ctx)
    try:
        from .project import discover_storage

        discovery = discover_storage(state.root)
        if discovery.status == "uninitialized":
            result = NextActionResult(
                command="memoryledger init", reason="Project is not initialized."
            )
            emit_success(
                state,
                "next-action",
                result=result.to_dict(),
                human_output=f"{result.command}\n{result.reason}",
            )
            return
        _config, store = _load_from_root(state.root)
        candidates = [m for m in store.all_memories() if m.status == "candidate"]
        if candidates:
            result = NextActionResult(
                command="memoryledger review list",
                reason=f"{len(candidates)} candidate memories require review.",
                context={"candidate_count": len(candidates)},
            )
            emit_success(
                state,
                "next-action",
                result=result.to_dict(),
                human_output=f"{result.command}\n{result.reason}",
            )
            return
        result = NextActionResult(
            command="no action",
            reason="Project is healthy with no pending actions.",
        )
        emit_success(
            state,
            "next-action",
            result=result.to_dict(),
            human_output=f"{result.command}\n{result.reason}",
        )
    except Exception as exc:
        _handle_error(exc, state)


# -- schema list --
@schema_app.command("list")
def schema_list() -> None:
    """List available schema names."""
    state = _get_state()
    names = ["memory", "evidence", "tool-config", "migration-bundle"]
    if state.json_output:
        from ledgercore.cli import SuccessEnvelope

        typer.echo(
            SuccessEnvelope(
                tool="memoryledger", command="schema list", result={"schemas": names}
            ).to_json()
        )
    else:
        typer.echo("\n".join(names))


# -- schema show --
@schema_app.command("show")
def schema_show(
    name: str = typer.Argument(...),
) -> None:
    """Show field definitions for a schema."""
    state = _get_state()
    data = _schema_values()
    if name in data:
        if state.json_output:
            from ledgercore.cli import SuccessEnvelope

            typer.echo(
                SuccessEnvelope(
                    tool="memoryledger",
                    command="schema show",
                    result={"name": name, "values": data[name]},
                ).to_json()
            )
        else:
            typer.echo(f"{name}: {', '.join(data[name])}")
    else:
        raise MemoryledgerError(
            "NOT_FOUND",
            f"Schema '{name}' not found. Available: {', '.join(data.keys())}",
        )


# -- config show --
@config_app.command("show")
def config_show(ctx: typer.Context) -> None:
    """Show effective configuration with source tracking."""
    state = get_state(ctx)
    try:
        from .project import (
            discover_storage,
            resolve_workspace,
            workspace_as_compat_config,
        )

        discovery = discover_storage(state.root)
        if discovery.status == "uninitialized":
            raise MemoryledgerError("NO_CONFIG", "Run `memoryledger init` first.")
        workspace = resolve_workspace(state.root)
        config = workspace_as_compat_config(workspace)
        result = {
            "project_root": str(config.root),
            "config_path": str(config.config_path),
            "storage_dir": str(config.storage_dir),
            "artifacts_dir": str(config.artifacts_dir)
            if config.artifacts_dir
            else None,
            "project_name": config.project_name,
            "project_uuid": config.project_uuid,
            "ledger_code": config.ledger_code,
            "render": {
                "sort_order": config.render.sort_order,
            },
        }
        human = "\n".join(f"{k}: {v}" for k, v in result.items())
        emit_success(state, "config show", result=result, human_output=human)
    except Exception as exc:
        _handle_error(exc)


# -- config validate --
@config_app.command("validate")
def config_validate(ctx: typer.Context) -> None:
    """Validate configuration without writing."""
    state = get_state(ctx)
    try:
        from .project import discover_storage, resolve_workspace

        discovery = discover_storage(state.root)
        if discovery.status == "uninitialized":
            raise MemoryledgerError("NO_CONFIG", "Run `memoryledger init` first.")
        resolve_workspace(state.root)
        emit_success(
            state,
            "config validate",
            result={"valid": True, "status": "ok"},
            human_output="ok",
        )
    except Exception as exc:
        _handle_error(exc)


# -- storage set --
@storage_app.command("set")
def storage_set(
    ctx: typer.Context,
    mount: str = typer.Argument(...),
    storage: str = typer.Option(..., "--storage"),
    storage_root: Path | None = typer.Option(None, "--storage-root"),
    scope: str = typer.Option("project", "--scope"),
) -> None:
    """Set a mount's storage kind and scope."""
    state = get_state(ctx)
    try:
        if mount not in ("data", "artifacts"):
            raise MemoryledgerError(
                "INVALID_ARGUMENT", f"Unknown mount: {mount}. Valid: data, artifacts"
            )
        if storage not in ("project", "external", "user-data", "cache"):
            raise MemoryledgerError(
                "INVALID_ARGUMENT", f"Unknown storage kind: {storage}"
            )
        if mount == "data" and storage == "cache":
            raise MemoryledgerError(
                "INVALID_ARGUMENT", "data mount cannot use cache storage"
            )
        raise MemoryledgerError(
            "FEATURE_UNAVAILABLE",
            "storage set is not yet implemented. Use `migrate plan storage-layout` for topology changes.",
        )
    except Exception as exc:
        _handle_error(exc, state)


# -- storage clear-override --
@storage_app.command("clear-override")
def storage_clear_override(
    ctx: typer.Context,
    mount: str = typer.Argument(...),
) -> None:
    """Remove a local mount override."""
    state = get_state(ctx)
    try:
        if mount not in ("data", "artifacts"):
            raise MemoryledgerError("INVALID_ARGUMENT", f"Unknown mount: {mount}")
        raise MemoryledgerError(
            "FEATURE_UNAVAILABLE",
            "storage clear-override is not yet implemented.",
        )
    except Exception as exc:
        _handle_error(exc, state)


# -- migrate status, plan, apply, recover, cleanup --
@migrate_app.command("status")
def migrate_status(ctx: typer.Context) -> None:
    """Show migration status for all registered migrations."""
    state = get_state(ctx)
    try:
        from .migrations.registry import REGISTRY

        migrations = REGISTRY.status(state.root)
        result = {"migrations": migrations}
        human = "\n".join(
            f"{m['name']}: {'applied' if m.get('applied') else 'pending'}"
            for m in migrations
        )
        emit_success(state, "migrate status", result=result, human_output=human)
    except Exception as exc:
        _handle_error(exc, state)


@migrate_app.command("plan")
def migrate_plan(
    ctx: typer.Context,
    migration: str | None = typer.Argument(None),
    output: Path | None = typer.Option(None, "--output", "-o"),
    adopt_project_uuid: bool = typer.Option(False, "--adopt-project-uuid"),
) -> None:
    """Generate a read-only migration plan."""
    state = get_state(ctx)
    try:
        if migration is None:
            raise MemoryledgerError(
                "MISSING_MIGRATION",
                "Provide a migration name: storage-layout, storage-v2, linked-docs-dir",
            )
        from .migrations.registry import REGISTRY

        handler = REGISTRY.get(migration)
        result = handler.plan(
            state.root, output=output, adopt_project_uuid=adopt_project_uuid
        )
        emit_success(state, "migrate plan", result=result)
    except Exception as exc:
        _handle_error(exc, state)


@migrate_app.command("apply")
def migrate_apply(
    ctx: typer.Context,
    migration: str | None = typer.Argument(None),
    plan_file: Path | None = typer.Option(None, "--plan-file"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    adopt_project_uuid: bool = typer.Option(False, "--adopt-project-uuid"),
) -> None:
    """Apply a migration plan."""
    state = get_state(ctx)
    try:
        if migration is None:
            raise MemoryledgerError("MISSING_MIGRATION", "Provide a migration name")
        from .migrations.registry import REGISTRY

        handler = REGISTRY.get(migration)
        result = handler.apply(
            state.root,
            plan_file=plan_file,
            dry_run=dry_run,
            adopt_project_uuid=adopt_project_uuid,
        )
        emit_success(state, "migrate apply", result=result)
    except Exception as exc:
        _handle_error(exc, state)


@migrate_app.command("recover")
def migrate_recover(
    ctx: typer.Context,
    journal: Path = typer.Option(..., "--journal"),
    policy: str = typer.Option("auto", "--policy"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    migration: str | None = typer.Argument(None),
) -> None:
    """Recover from a migration journal."""
    state = get_state(ctx)
    try:
        if migration is None:
            # Default to storage-layout for backward compat
            migration = "storage-layout"
        from .migrations.registry import REGISTRY

        handler = REGISTRY.get(migration)
        result = handler.recover(
            state.root, journal=journal, policy=policy, dry_run=dry_run
        )
        emit_success(state, "migrate recover", result=result)
    except Exception as exc:
        _handle_error(exc, state)


@migrate_app.command("cleanup")
def migrate_cleanup(
    ctx: typer.Context,
    migration: str | None = typer.Argument(None),
    dry_run: bool = typer.Option(False, "--dry-run"),
    yes: bool = typer.Option(False, "--yes"),
) -> None:
    """Clean up legacy paths after successful migration."""
    state = get_state(ctx)
    try:
        if migration is None:
            raise MemoryledgerError("MISSING_MIGRATION", "Provide a migration name")
        from .migrations.registry import REGISTRY

        handler = REGISTRY.get(migration)
        result = handler.cleanup(state.root, dry_run=dry_run, confirm=yes)
        emit_success(state, "migrate cleanup", result=result)
    except Exception as exc:
        _handle_error(exc, state)


# ── Canonical template commands (registered on template_app) ──────────────
template_app.command("list")(templates_list)
template_app.command("show")(templates_show)
template_app.command("apply")(templates_apply)
template_app.command("sync")(templates_sync)
template_app.command("remove")(templates_remove)
