from __future__ import annotations

from pathlib import Path

from ledgercore.atomic import atomic_write_text

from ..errors import MemoryledgerError
from ..guardrails import safe_to_replace, validate_generated_text
from ..models import GENERATED_MARKER


def render_agents_md() -> str:
    """Render a small pointer to task-scoped memory and repository sources."""
    return (
        f"# Agent instructions\n\n{GENERATED_MARKER}\n\n"
        "- Before non-trivial changes, retrieve relevant project memory:\n"
        '  `memoryledger context --task "<task>" --path "<affected path>"`\n'
        "- Treat stale or superseded memories as historical evidence, not current rules.\n"
        "- Record a decision or lesson only when it is not reconstructable from "
        "the final tree.\n"
        "- See canonical repository docs for current architecture and APIs.\n"
        "- Keep CLI documentation, examples, and skill guidance aligned with "
        "registered commands.\n"
    )


def export_agents_md(root: Path, target: Path, max_chars: int) -> Path:
    """Write the minimal adapter without escaping the workspace or replacing manual files."""
    workspace = root.resolve()
    path = target if target.is_absolute() else workspace / target
    path = path.resolve()
    try:
        path.relative_to(workspace)
    except ValueError as exc:
        raise MemoryledgerError(
            "INVALID_ADAPTER_PATH", "adapter output must be inside the workspace"
        ) from exc

    text = render_agents_md()
    validate_generated_text(text, max_chars)
    safe_to_replace(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, text)
    return path
