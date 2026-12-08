from __future__ import annotations

import json
from pathlib import Path

from .conftest import invoke_ok


def test_remember_explicit_user_decision_is_active_and_provenanced(
    runner, work: Path
) -> None:
    invoke_ok(runner, ["init"])
    (work / "known.py").write_text("PROJECT_ID = 'canonical'\n")

    result = invoke_ok(
        runner,
        [
            "--json",
            "remember",
            "--type",
            "decision",
            "--summary",
            "Shared project identity is canonical",
            "--scope",
            "repo",
            "--source",
            "user",
            "--reason",
            "User explicitly selected the shared project identity.",
            "--path",
            "known.py",
            "--text",
            "Use the shared project identity for this repository.",
        ],
    )
    memory = json.loads(result.output)["result"]

    assert memory["status"] == "accepted"
    assert memory["validity_status"] == "active"
    assert memory["scope"] == "repo"
    assert memory["anchors"][0]["path"] == "known.py"
    assert {item["kind"] for item in memory["evidence_refs"]} == {
        "file",
        "user_approval",
    }


def test_remember_evidence_backed_agent_claim_remains_candidate(
    runner, work: Path
) -> None:
    invoke_ok(runner, ["init"])
    (work / "claim.py").write_text("def stable_identity():\n    return True\n")

    result = invoke_ok(
        runner,
        [
            "--json",
            "remember",
            "--type",
            "lesson",
            "--summary",
            "Stable identity should be reused",
            "--scope",
            "repo",
            "--source",
            "agent",
            "--path",
            "claim.py",
            "--admission",
            "not_cheaply_derivable",
            "--admission",
            "future_use",
            "--admission",
            "changes_future_action",
            "--text",
            "The shared helper avoids divergent identity decisions.",
        ],
    )
    memory = json.loads(result.output)["result"]

    assert memory["status"] == "candidate"
    assert memory["validity_status"] == "active"
    assert memory["anchors"][0]["kind"] == "path"
    assert memory["evidence_refs"][0]["uri"] == "claim.py"


def test_remember_rejects_non_user_claim_without_provenance(runner) -> None:
    invoke_ok(runner, ["init"])

    result = runner.invoke(
        __import__("memoryledger.cli", fromlist=["app"]).app,
        [
            "--json",
            "remember",
            "--type",
            "lesson",
            "--summary",
            "Unsupported claim",
            "--scope",
            "repo",
            "--source",
            "external",
            "--admission",
            "not_cheaply_derivable",
            "--admission",
            "future_use",
            "--admission",
            "changes_future_action",
            "--text",
            "Claim without a traceable source.",
        ],
    )

    assert result.exit_code != 0
    payload = json.loads(result.output)
    assert payload["ok"] is False
    assert payload["error"]["details"]["domain_code"] == "MISSING_PROVENANCE"


def test_remember_requires_three_admission_criteria_for_candidates(runner) -> None:
    from memoryledger.cli import app

    invoke_ok(runner, ["init"])
    result = runner.invoke(
        app,
        [
            "--json",
            "remember",
            "--type",
            "lesson",
            "--summary",
            "Weak candidate",
            "--scope",
            "repo",
            "--source",
            "agent",
            "--evidence-uri",
            "https://example.test/source",
            "--admission",
            "future_use",
            "--admission",
            "changes_future_action",
            "--text",
            "Claim with too few admission reasons.",
        ],
    )

    assert result.exit_code != 0
    payload = json.loads(result.output)
    assert payload["error"]["details"]["domain_code"] == "INSUFFICIENT_ADMISSION"


def test_remember_rejects_handoff_kind(runner) -> None:
    from memoryledger.cli import app

    invoke_ok(runner, ["init"])
    result = runner.invoke(
        app,
        [
            "remember",
            "--type",
            "handoff",
            "--summary",
            "Temporary task state",
            "--scope",
            "repo",
            "--text",
            "Do not capture this as durable memory.",
        ],
    )

    assert result.exit_code != 0
    assert "invalid_kind" in result.output
