from __future__ import annotations

import json

from .conftest import invoke_ok


def _remember(runner, summary: str, content: str) -> None:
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
            "--text",
            content,
        ],
    )


def test_recall_json_contract_limits_items_and_explains_scores(runner, work) -> None:
    invoke_ok(runner, ["init"])
    _remember(runner, "Database decision alpha", "Keep database state consistent.")
    _remember(runner, "Database decision beta", "Preserve database recovery.")
    _remember(runner, "Database decision gamma", "Database readers need stable state.")

    args = [
        "--json",
        "recall",
        "--query",
        "database",
        "--max-items",
        "2",
        "--budget-chars",
        "2000",
        "--explain-score",
    ]
    payload = json.loads(invoke_ok(runner, args).output)
    result = payload["result"]

    assert payload["ok"] is True
    assert result["query"] == "database"
    assert result["count"] == 2
    assert result["max_items"] == 2
    assert result["used_chars"] <= result["budget_chars"]
    assert result["truncated"] is True
    assert [item["id"] for item in result["items"]] == [
        "memory-0001",
        "memory-0002",
    ]
    assert result["items"][0]["score"] > 0
    assert "+25 task keyword overlap (database)" in result["items"][0]["reasons"]
    assert result == json.loads(invoke_ok(runner, args).output)["result"]


def test_recall_deduplicates_same_subject_title(runner, work) -> None:
    invoke_ok(runner, ["init"])
    _remember(runner, "Shared database invariant", "Use one stable transaction model.")
    _remember(runner, "Shared database invariant", "Keep recovery aligned with writes.")

    payload = json.loads(
        invoke_ok(
            runner,
            ["--json", "recall", "--query", "database", "--max-items", "10"],
        ).output
    )

    assert payload["result"]["count"] == 1
    assert [item["id"] for item in payload["result"]["items"]] == ["memory-0001"]


def test_recall_respects_character_budget(runner, work) -> None:
    invoke_ok(runner, ["init"])
    _remember(runner, "Storage long policy", "Long storage detail. " * 80)
    _remember(runner, "Storage short policy", "Short.")

    payload = json.loads(
        invoke_ok(
            runner,
            [
                "--json",
                "recall",
                "--query",
                "storage",
                "--budget-chars",
                "100",
            ],
        ).output
    )
    result = payload["result"]

    assert result["used_chars"] <= 100
    assert result["truncated"] is True
    assert [item["id"] for item in result["items"]] == ["memory-0002"]
