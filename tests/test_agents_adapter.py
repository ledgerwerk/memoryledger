from __future__ import annotations

from pathlib import Path

from memoryledger.cli import app
from memoryledger.models import GENERATED_MARKER

from .conftest import invoke_ok


def test_minimal_agents_adapter_is_generated_and_protects_manual_targets(
    runner, work: Path
) -> None:
    invoke_ok(runner, ["init"])
    manual = work / "AGENTS.md"
    manual.write_text("# Manual guidance\n")

    result = runner.invoke(app, ["agents", "adapter", "--output", "AGENTS.md"])
    assert result.exit_code != 0
    assert "manual_file" in result.output
    assert manual.read_text() == "# Manual guidance\n"

    invoke_ok(runner, ["agents", "adapter", "--output", "generated/AGENTS.md"])
    generated = (work / "generated/AGENTS.md").read_text()
    assert GENERATED_MARKER in generated
    assert "memoryledger context --task" in generated
    assert "Treat stale or superseded memories as historical evidence" in generated
    assert "skill guidance aligned with registered commands" in generated
    assert "memory-0001" not in generated
    assert "## Procedures" not in generated

    escaped_path = work.parent / f"{work.name}-escaped.md"
    escaped = runner.invoke(
        app, ["agents", "adapter", "--output", f"../{escaped_path.name}"]
    )
    assert escaped.exit_code != 0
    assert "invalid_adapter_path" in escaped.output
    assert not escaped_path.exists()

    printed = invoke_ok(runner, ["agents", "adapter", "--print"]).output
    assert printed == generated
    assert manual.read_text() == "# Manual guidance\n"
