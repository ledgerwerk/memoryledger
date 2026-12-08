from __future__ import annotations

import json
from pathlib import Path

from memoryledger.context import build_context
from memoryledger.models import Memory

from .conftest import invoke_ok


def _remember(runner, summary: str, content: str, path: str) -> None:
    invoke_ok(
        runner,
        [
            "remember",
            "--type",
            "decision",
            "--summary",
            summary,
            "--scope",
            "repo",
            "--source",
            "user",
            "--reason",
            f"Explicit decision: {summary}",
            "--path",
            path,
            "--text",
            content,
        ],
    )


def _context_memory(
    memory_id: str,
    title: str,
    *,
    status: str = "accepted",
    kind: str = "lesson",
    applies_when: list[str] | None = None,
    invalidates_when: list[str] | None = None,
) -> Memory:
    return Memory(
        id=memory_id,
        kind=kind,
        title=title,
        status=status,
        priority=100,
        scope="repo",
        scope_path="",
        render_target="none",
        source="test",
        created_version=1,
        modified_version=1,
        applies_when=applies_when or [],
        invalidates_when=invalidates_when or [],
    )


def _snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def test_context_separates_stale_warnings_and_is_read_only(runner, work: Path) -> None:
    invoke_ok(runner, ["init"])
    current_path = "src/storage.py"
    stale_path = "legacy/old-storage.py"
    (work / current_path).parent.mkdir()
    (work / current_path).write_text("def stable_storage():\n    return True\n")
    (work / stale_path).parent.mkdir()
    (work / stale_path).write_text("def old_storage():\n    return False\n")
    _remember(
        runner, "Storage migration invariant", "Preserve storage state.", current_path
    )
    _remember(
        runner, "Old storage approach", "Do not use the removed backend.", stale_path
    )
    (work / stale_path).unlink()
    before = _snapshot(work)

    args = [
        "context",
        "--task",
        "storage migration",
        "--path",
        current_path,
        "--budget-chars",
        "1000",
    ]
    payload = json.loads(invoke_ok(runner, ["--json", *args]).output)
    result = payload["result"]
    markdown = invoke_ok(runner, args).output.rstrip("\n")

    assert payload["ok"] is True
    assert result["markdown"] == markdown
    assert result["used_chars"] == len(markdown)
    assert result["used_chars"] <= result["budget_chars"]
    assert [item["id"] for item in result["items"]] == ["memory-0001"]
    assert result["warnings"][0]["id"] == "memory-0002"
    assert result["warnings"][0]["status"] == "stale"
    assert "## Warnings (not current)" in markdown
    assert "Old storage approach" in markdown
    assert "Do not use the removed backend." not in markdown

    exact_budget = result["used_chars"]
    exact = json.loads(
        invoke_ok(
            runner,
            [
                "--json",
                "context",
                "--task",
                "storage migration",
                "--path",
                current_path,
                "--budget-chars",
                str(exact_budget),
            ],
        ).output
    )["result"]
    assert exact["used_chars"] == exact_budget
    assert exact["markdown"] == markdown
    assert _snapshot(work) == before


def test_context_renders_conditions_and_excludes_candidates_and_handoffs(
    tmp_path: Path,
) -> None:
    current = _context_memory(
        "memory-0001",
        "Shared migration resolver",
        applies_when=["schema-3 workspaces are supported"],
        invalidates_when=["the shared resolver is removed"],
    )
    candidate = _context_memory(
        "memory-0002", "Proposed migration resolver", status="candidate"
    )
    handoff = _context_memory("memory-0003", "Migration handoff", kind="handoff")
    contents = {
        current.id: "Use one resolver for project paths.",
        candidate.id: "Use the proposed resolver.",
        handoff.id: "Continue the migration later.",
    }

    result = build_context(
        tmp_path,
        [candidate, handoff, current],
        contents,
        task="shared migration resolver",
        budget_chars=1200,
    )
    data = result.to_dict(contents)

    assert [item.memory.id for item in result.items] == ["memory-0001"]
    assert "Applies when: schema-3 workspaces are supported" in result.markdown
    assert "Invalidated when: the shared resolver is removed" in result.markdown
    assert data["items"][0]["applies_when"] == ["schema-3 workspaces are supported"]
    assert result.used_chars <= result.budget_chars
    assert result.used_chars == len(result.markdown)


def test_context_does_not_render_raw_ingested_run_events(runner, work: Path) -> None:
    invoke_ok(runner, ["init"])
    raw_text = "UNTRUSTED_RAW_SESSION_SENTINEL"
    session_file = work / "session.json"
    session_file.write_text(
        json.dumps(
            {
                "schema": "memoryledger.session.v1",
                "session": {"id": "raw-context-session", "source": "fixture"},
                "entries": [
                    {
                        "id": "user-1",
                        "type": "user_message",
                        "timestamp": "2026-12-08T12:00:00Z",
                        "text": raw_text,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    invoke_ok(runner, ["ingest", "--file", str(session_file), "--json"])

    result = invoke_ok(
        runner,
        ["--json", "context", "--task", "database migration"],
    )

    assert raw_text not in result.output
    assert json.loads(result.output)["result"]["count"] == 0
