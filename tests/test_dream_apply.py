from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from memoryledger.adapters.sessions import SESSION_V1_SCHEMA
from memoryledger.cli import app
from memoryledger.consolidation import DREAM_ID_FORMAT

from .conftest import invoke_ok


def _ingest(runner: CliRunner, work: Path) -> str:
    session_file = work / "session.json"
    session_file.write_text(
        json.dumps(
            {
                "schema": SESSION_V1_SCHEMA,
                "session": {
                    "id": "sanitized-fixture-session",
                    "source": "fixture-harness",
                    "started_at": "2026-12-08T11:59:00Z",
                    "ended_at": "2026-12-08T12:00:00Z",
                },
                "entries": [
                    {
                        "id": "user-1",
                        "type": "user_message",
                        "timestamp": "2026-12-08T11:59:30Z",
                        "text": "Use the shared project resolver for storage paths.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    result = json.loads(
        invoke_ok(
            runner,
            ["ingest", "--file", str(session_file), "--json"],
        ).output
    )
    return result["result"]["run_id"]


def _proposal(run_id: str, dream_id: str) -> dict[str, object]:
    return {
        "schema_version": 1,
        "dream_id": dream_id,
        "run_ids": [run_id],
        "proposals": [
            {
                "proposal_id": "proposal-001",
                "kind": "lesson",
                "summary": "Use the shared resolver for storage paths",
                "content": "When loading project storage, use the shared resolver helper.",
                "scope": "file",
                "scope_path": "memoryledger/project.py",
                "admission": [
                    "not_cheaply_derivable",
                    "future_use",
                    "changes_future_action",
                ],
                "applies_when": ["When loading project storage paths"],
                "invalidates_when": ["When the shared resolver is removed"],
                "evidence_events": [f"{run_id}#event-0001"],
                "anchors": [{"kind": "path", "path": "memoryledger/project.py"}],
                "relations": {},
            }
        ],
    }


def _load_proposal_fixture(
    fixture_name: str, run_id: str, dream_id: str
) -> dict[str, object]:
    fixture_path = Path(__file__).parent / "fixtures" / fixture_name
    payload = fixture_path.read_text(encoding="utf-8")
    payload = payload.replace("__DREAM_ID__", dream_id).replace("__RUN_ID__", run_id)
    return json.loads(payload)


def _apply_file(runner: CliRunner, work: Path, payload: dict[str, object]):
    proposal_file = work / "proposals.json"
    proposal_file.write_text(json.dumps(payload), encoding="utf-8")
    return invoke_ok(
        runner,
        ["dream", "apply", "--file", str(proposal_file), "--json"],
    )


def test_dream_apply_accepts_sanitized_valid_fixture(
    runner: CliRunner, work: Path
) -> None:
    invoke_ok(runner, ["init"])
    source_file = work / "memoryledger" / "project.py"
    source_file.parent.mkdir()
    source_file.write_text(
        "def resolve_storage():\n    return None\n", encoding="utf-8"
    )
    run_id = _ingest(runner, work)
    dream_id = DREAM_ID_FORMAT.new()
    payload = _load_proposal_fixture("dream_proposals_valid.json", run_id, dream_id)

    result = json.loads(_apply_file(runner, work, payload).output)["result"]
    outcome = result["outcomes"][0]
    assert outcome["action"] == "created"
    memory = json.loads(
        invoke_ok(
            runner,
            ["memory", "show", outcome["memory_id"], "--content", "--json"],
        ).output
    )["result"]
    assert memory["status"] == "candidate"
    assert memory["evidence_refs"][0]["uri"] == f"run:{run_id}#event-0001"


def test_dream_apply_creates_candidate_with_run_evidence_and_is_idempotent(
    runner: CliRunner, work: Path
) -> None:
    invoke_ok(runner, ["init"])
    related_memory_id = invoke_ok(
        runner,
        [
            "memory",
            "create",
            "--kind",
            "decision",
            "--title",
            "Resolver decision",
            "--text",
            "Use the shared project resolver.",
            "--render-target",
            "none",
        ],
    ).output.strip()
    source_file = work / "memoryledger" / "project.py"
    source_file.parent.mkdir()
    source_file.write_text(
        "def resolve_storage():\n    return None\n", encoding="utf-8"
    )
    run_id = _ingest(runner, work)
    dream_id = DREAM_ID_FORMAT.new()
    payload = _proposal(run_id, dream_id)
    proposals = payload["proposals"]
    assert isinstance(proposals, list)
    proposal = proposals[0]
    assert isinstance(proposal, dict)
    proposal["relations"] = {"refines": [related_memory_id]}

    first = json.loads(
        runner.invoke(
            app,
            ["dream", "apply", "--stdin", "--json"],
            input=json.dumps(payload),
        ).output
    )["result"]
    outcome = first["outcomes"][0]
    memory_id = outcome["memory_id"]
    assert outcome["action"] == "created"

    memory = json.loads(
        invoke_ok(runner, ["memory", "show", memory_id, "--content", "--json"]).output
    )["result"]
    assert memory["status"] == "candidate"
    assert memory["validity_status"] == "active"
    assert memory["render_target"] == "none"
    assert memory["source"] == "agent"
    assert memory["origin"] == f"dream:{dream_id}:proposal-001"
    assert memory["origin_hash"].startswith("sha256:")
    assert (
        memory["content"].rstrip()
        == "When loading project storage, use the shared resolver helper."
    )
    assert memory["applies_when"] == ["When loading project storage paths"]
    assert memory["invalidates_when"] == ["When the shared resolver is removed"]
    assert memory["anchors"][0]["path"] == "memoryledger/project.py"
    assert memory["relations"]["refines"] == [related_memory_id]
    assert len(memory["evidence_refs"]) == 1

    evidence = memory["evidence_refs"][0]
    assert evidence["kind"] == "run"
    assert evidence["uri"] == f"run:{run_id}#event-0001"
    assert evidence["content_hash"].startswith("sha256:")
    assert evidence["timestamp"] == "2026-12-08T11:59:30Z"

    receipt_path = (
        work / ".ledger" / "memoryledger" / "data" / "dreams" / f"{dream_id}.yaml"
    )
    receipt = yaml.safe_load(receipt_path.read_text(encoding="utf-8"))
    assert receipt["applied"] == {"proposal-001": memory_id}
    assert receipt["proposal_count"] == 1
    assert receipt["ignored"] == []

    second = json.loads(_apply_file(runner, work, payload).output)["result"]
    assert second["outcomes"] == [
        {"proposal_id": "proposal-001", "memory_id": memory_id, "action": "unchanged"}
    ]
    assert second["receipt"]["created_at"] == first["receipt"]["created_at"]
    assert (
        len(list((work / ".ledger/memoryledger/data/memories").glob("memory-*.md")))
        == 2
    )
    changed_payload = json.loads(json.dumps(payload))
    changed_proposals = changed_payload["proposals"]
    assert isinstance(changed_proposals, list)
    changed_proposal = changed_proposals[0]
    assert isinstance(changed_proposal, dict)
    changed_proposal["content"] = "Use a different project storage resolver."
    conflict_file = work / "conflicting-proposals.json"
    conflict_file.write_text(json.dumps(changed_payload), encoding="utf-8")
    conflict = runner.invoke(
        app,
        ["dream", "apply", "--file", str(conflict_file), "--json"],
    )
    assert conflict.exit_code != 0
    assert (
        len(list((work / ".ledger/memoryledger/data/memories").glob("memory-*.md")))
        == 2
    )


def test_dream_apply_prevalidates_the_entire_batch_before_writing(
    runner: CliRunner, work: Path
) -> None:
    invoke_ok(runner, ["init"])
    run_id = _ingest(runner, work)
    payload = _proposal(run_id, DREAM_ID_FORMAT.new())
    proposals = payload["proposals"]
    assert isinstance(proposals, list)
    invalid_proposal = dict(proposals[0])
    invalid_proposal["proposal_id"] = "proposal-002"
    invalid_proposal["evidence_events"] = [f"{run_id}#event-9999"]
    proposals.append(invalid_proposal)
    proposal_file = work / "invalid-proposals.json"
    proposal_file.write_text(json.dumps(payload), encoding="utf-8")

    result = runner.invoke(
        app,
        ["dream", "apply", "--file", str(proposal_file), "--json"],
    )

    assert result.exit_code != 0
    data_root = work / ".ledger" / "memoryledger" / "data"
    assert list((data_root / "memories").glob("memory-*.md")) == []
    assert not (data_root / "dreams").exists()


def test_dream_apply_rejects_sanitized_fixture_batch_without_writes(
    runner: CliRunner, work: Path
) -> None:
    invoke_ok(runner, ["init"])
    source_file = work / "memoryledger" / "project.py"
    source_file.parent.mkdir()
    source_file.write_text(
        "def resolve_storage():\n    return None\n", encoding="utf-8"
    )
    run_id = _ingest(runner, work)
    dream_id = DREAM_ID_FORMAT.new()
    payload = _load_proposal_fixture("dream_proposals_rejected.json", run_id, dream_id)

    data_root = work / ".ledger" / "memoryledger" / "data"
    run_dir = data_root / "runs" / run_id
    before_run = {path.name: path.read_bytes() for path in run_dir.iterdir()}
    before_storage = (data_root / "storage.yaml").read_bytes()
    proposal_file = work / "rejected-fixture-proposals.json"
    proposal_file.write_text(json.dumps(payload), encoding="utf-8")
    result = runner.invoke(
        app, ["dream", "apply", "--file", str(proposal_file), "--json"]
    )

    assert result.exit_code != 0
    assert "RUN_EVENT_NOT_FOUND" in result.output
    assert {path.name: path.read_bytes() for path in run_dir.iterdir()} == before_run
    assert (data_root / "storage.yaml").read_bytes() == before_storage
    assert list((data_root / "memories").glob("memory-*.md")) == []
    assert not (data_root / "dreams").exists()


@pytest.mark.parametrize(
    "failure",
    ["missing_event", "invalid_relation", "unsafe_content", "invalid_scope"],
)
def test_dream_apply_rejects_invalid_proposals_without_writes(
    runner: CliRunner, work: Path, failure: str
) -> None:
    invoke_ok(runner, ["init"])
    source_file = work / "memoryledger" / "project.py"
    source_file.parent.mkdir()
    source_file.write_text(
        "def resolve_storage():\n    return None\n", encoding="utf-8"
    )
    run_id = _ingest(runner, work)
    payload = _proposal(run_id, DREAM_ID_FORMAT.new())
    proposals = payload["proposals"]
    assert isinstance(proposals, list)
    proposal = proposals[0]
    assert isinstance(proposal, dict)
    if failure == "missing_event":
        proposal["evidence_events"] = [f"{run_id}#event-9999"]
    elif failure == "invalid_relation":
        proposal["relations"] = {"refines": ["memory-9999"]}
    elif failure == "unsafe_content":
        proposal["content"] = "password=abcdefghijklmnop"
    else:
        proposal["scope"] = "unknown-scope"

    data_root = work / ".ledger" / "memoryledger" / "data"
    run_dir = data_root / "runs" / run_id
    before_run = {path.name: path.read_bytes() for path in run_dir.iterdir()}
    before_storage = (data_root / "storage.yaml").read_bytes()
    proposal_file = work / "invalid-proposal.json"
    proposal_file.write_text(json.dumps(payload), encoding="utf-8")
    result = runner.invoke(
        app,
        ["dream", "apply", "--file", str(proposal_file), "--json"],
    )

    assert result.exit_code != 0
    assert {path.name: path.read_bytes() for path in run_dir.iterdir()} == before_run
    assert (data_root / "storage.yaml").read_bytes() == before_storage
    assert list((data_root / "memories").glob("memory-*.md")) == []
    assert not (data_root / "dreams").exists()
