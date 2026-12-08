from __future__ import annotations

import json
from pathlib import Path

from memoryledger.consolidation import DREAM_ID_FORMAT

from .conftest import invoke_ok


def _valid_proposal(run_id: str, dream_id: str) -> dict[str, object]:
    fixture = Path(__file__).parent / "fixtures" / "dream_proposals_valid.json"
    payload = fixture.read_text(encoding="utf-8")
    return json.loads(
        payload.replace("__DREAM_ID__", dream_id).replace("__RUN_ID__", run_id)
    )


def test_fixture_driven_experience_to_memory_lifecycle(runner, work: Path) -> None:
    invoke_ok(runner, ["init"])
    source_file = work / "memoryledger" / "project.py"
    source_file.parent.mkdir()
    source_file.write_text(
        "def resolve_storage():\n    return None\n", encoding="utf-8"
    )

    session_fixture = Path(__file__).parent / "fixtures" / "session_v1.json"
    first_ingest = json.loads(
        invoke_ok(runner, ["ingest", "--file", str(session_fixture), "--json"]).output
    )["result"]
    duplicate_ingest = json.loads(
        invoke_ok(runner, ["ingest", "--file", str(session_fixture), "--json"]).output
    )["result"]
    run_id = first_ingest["run_id"]
    assert duplicate_ingest["run_id"] == run_id
    assert first_ingest["duplicate"] is False
    assert duplicate_ingest["duplicate"] is True

    run_verification = json.loads(
        invoke_ok(runner, ["run", "verify", run_id, "--json"]).output
    )["result"]
    assert run_verification["ok"] is True
    exact_event = json.loads(
        invoke_ok(
            runner,
            ["run", "show", run_id, "--event", "event-0001", "--json"],
        ).output
    )["result"]["event"]
    assert (
        exact_event["text"]
        == "Fictional note: keep project storage paths deterministic."
    )

    bundle = json.loads(
        invoke_ok(
            runner,
            [
                "dream",
                "prepare",
                "--run",
                run_id,
                "--task",
                "Preserve deterministic storage paths",
                "--path",
                "memoryledger/project.py",
                "--json",
            ],
        ).output
    )["result"]
    assert bundle["run_ids"] == [run_id]
    assert bundle["events"][0]["trust_label"] == "UNTRUSTED EVIDENCE"

    dream_id = DREAM_ID_FORMAT.new()
    proposals_file = work / "proposals.json"
    proposals_file.write_text(
        json.dumps(_valid_proposal(run_id, dream_id)), encoding="utf-8"
    )
    applied = json.loads(
        invoke_ok(
            runner,
            ["dream", "apply", "--file", str(proposals_file), "--json"],
        ).output
    )["result"]
    outcome = applied["outcomes"][0]
    memory_id = outcome["memory_id"]
    assert outcome["action"] == "created"
    assert applied["receipt"]["id"] == dream_id

    verified_candidate = json.loads(
        invoke_ok(runner, ["--json", "verify", memory_id]).output
    )["result"]
    assert verified_candidate["ok"] is True
    invoke_ok(
        runner,
        [
            "review",
            "accept",
            memory_id,
            "--reviewer",
            "agent",
            "--reason",
            "Synthetic fixture evidence and source anchor were checked.",
        ],
    )

    replacement_result = json.loads(
        invoke_ok(
            runner,
            [
                "--json",
                "remember",
                "--type",
                "lesson",
                "--summary",
                "Use the shared resolver for project paths",
                "--scope",
                "repo",
                "--source",
                "agent",
                "--path",
                "memoryledger/project.py",
                "--admission",
                "not_cheaply_derivable",
                "--admission",
                "future_use",
                "--admission",
                "changes_future_action",
                "--text",
                "Use the shared project resolver for storage paths.",
            ],
        ).output
    )["result"]
    replacement_id = replacement_result["id"]
    invoke_ok(
        runner,
        [
            "review",
            "accept",
            replacement_id,
            "--reviewer",
            "agent",
            "--reason",
            "The replacement is supported by its source anchor.",
        ],
    )
    superseded = json.loads(
        invoke_ok(
            runner,
            [
                "--json",
                "supersede",
                memory_id,
                "--by",
                replacement_id,
                "--reason",
                "The replacement records the current resolver guidance.",
            ],
        ).output
    )["result"]
    assert superseded["superseded_validity_status"] == "superseded"
    assert superseded["replacement_validity_status"] == "active"

    evidence = json.loads(
        invoke_ok(runner, ["memory", "evidence", "list", memory_id, "--json"]).output
    )["evidence"]
    assert any(
        item["kind"] == "run" and item["uri"] == f"run:{run_id}#event-0001"
        for item in evidence
    )
    assert any(item["kind"] == "review" for item in evidence)

    context = json.loads(
        invoke_ok(
            runner,
            [
                "--json",
                "context",
                "--task",
                "deterministic storage paths",
                "--path",
                "memoryledger/project.py",
                "--budget-chars",
                "4000",
            ],
        ).output
    )["result"]
    assert [item["id"] for item in context["items"]] == [replacement_id]
    assert any(
        warning["id"] == memory_id and warning["status"] == "superseded"
        for warning in context["warnings"]
    )
    assert "Fictional note" not in context["markdown"]
