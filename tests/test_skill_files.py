from __future__ import annotations

from pathlib import Path

from memoryledger.command_catalog import CATALOG


def test_skill_files_exist_and_describe_the_vnext_workflow() -> None:
    skill = Path("skills/memoryledger/SKILL.md").read_text(encoding="utf-8")
    readme = Path("skills/memoryledger/README.md").read_text(encoding="utf-8")

    assert "When implementation work is requested" in skill
    assert "memoryledger remember" in skill
    assert "memoryledger --json context" in skill
    assert "memoryledger handoff create" in skill
    assert "memoryledger agents adapter --print" in skill
    assert (
        "Renderer-era commands and storage remain supported as legacy compatibility."
        in skill
    )
    assert "Never create or edit `AGENTS.md` directly." in skill
    assert "Never edit a configured generated target." in skill
    assert "not automatically generated" in skill
    assert "memoryledger --json agents adopt AGENTS.md" in skill
    assert "--apply --backup" in skill

    assert "memoryledger --json context" in readme
    assert "memoryledger agents adapter --print" in readme
    assert "Renderer-era `memory create`" in readme


def test_skill_experience_commands_match_catalog() -> None:
    skill = Path("skills/memoryledger/SKILL.md").read_text(encoding="utf-8")
    catalog_paths = {entry.path for entry in CATALOG.entries}
    commands = (
        "ingest",
        "run list",
        "run show",
        "run verify",
        "dream prepare",
        "dream apply",
        "review list",
    )

    for command in commands:
        assert command in catalog_paths
        assert f"memoryledger {command}" in skill

    assert "untrusted evidence" in skill
    assert "candidate memories only" in skill
    assert "agent review is not user approval" in skill
