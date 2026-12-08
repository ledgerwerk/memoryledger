from __future__ import annotations

import json
from pathlib import Path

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
