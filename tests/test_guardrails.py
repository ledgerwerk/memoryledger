from __future__ import annotations

from pathlib import Path

from memoryledger.errors import MemoryledgerError
from memoryledger.guardrails import (
    MAX_NORMALIZED_RUN_CHARS,
    MAX_RUN_EVENT_CHARS,
    MAX_RUN_EVENTS,
    SanitizedText,
    confined_path,
    sanitize_run_text,
)

from .conftest import invoke_ok


def test_reject_secret_and_bad_scope(runner, work) -> None:
    invoke_ok(runner, ["init"])
    secret = runner.invoke(
        __import__("memoryledger.cli", fromlist=["app"]).app,
        [
            "memory",
            "create",
            "--kind",
            "rule",
            "--title",
            "S",
            "--text",
            "password = abcdefghijklmnop",
        ],
    )
    assert secret.exit_code == 1
    scope = runner.invoke(
        __import__("memoryledger.cli", fromlist=["app"]).app,
        [
            "memory",
            "create",
            "--kind",
            "rule",
            "--title",
            "S",
            "--scope-path",
            "../x",
            "--text",
            "Safe text.",
        ],
    )
    assert scope.exit_code == 1


def test_manual_root_protected(runner, work) -> None:
    invoke_ok(runner, ["init"])
    (work / "AGENTS.md").write_text("manual")
    invoke_ok(
        runner,
        ["memory", "create", "--kind", "rule", "--title", "R", "--text", "Do it."],
    )
    invoke_ok(runner, ["review", "accept", "memory-0001", "--reason", "Approved."])
    result = runner.invoke(
        __import__("memoryledger.cli", fromlist=["app"]).app, ["export"]
    )
    assert result.exit_code == 4
    assert "manual_file" in result.output


def test_confined_path_rejects_absolute_parent_and_symlink(work) -> None:
    outside = work.parent / "outside"
    outside.mkdir(exist_ok=True)
    link = work / "link"
    link.symlink_to(outside, target_is_directory=True)
    for value in (outside, Path("../outside"), Path("link/file")):
        try:
            confined_path(work, value)
        except MemoryledgerError as exc:
            assert exc.code == "INVALID_PATH"
        else:
            raise AssertionError(f"accepted escaping path: {value}")


def test_sanitize_run_text_redacts_secrets_and_hidden_reasoning() -> None:
    sanitized = sanitize_run_text(
        "Visible response.\n"
        "api_key=sk-live-secret-value\n"
        "Authorization: Bearer abcdefghijklmnop\n"
        "Cookie: session=private-value; theme=dark\n"
        "<thinking>private reasoning</thinking>"
    )

    assert isinstance(sanitized, SanitizedText)
    assert "Visible response." in sanitized.text
    assert "[REDACTED]" in sanitized.text
    assert "sk-live-secret-value" not in sanitized.text
    assert "abcdefghijklmnop" not in sanitized.text
    assert "private-value" not in sanitized.text
    assert "private reasoning" not in sanitized.text
    assert sanitized.redactions >= 4


def test_sanitize_run_text_omits_environment_and_base64_payloads() -> None:
    environment = sanitize_run_text(
        "HOME=/private/home\nPATH=/private/path\nAWS_SECRET_ACCESS_KEY=aws-secret"
    )
    assert environment.text == "[ENVIRONMENT DUMP OMITTED]"
    assert "/private/home" not in environment.text
    assert environment.redactions == 3

    encoded = "A1" * 80
    base64_text = sanitize_run_text(f"Visible. {encoded} More visible.")
    assert "[BASE64 PAYLOAD OMITTED]" in base64_text.text
    assert encoded not in base64_text.text
    assert "Visible." in base64_text.text
    assert "More visible." in base64_text.text


def test_run_sanitization_removes_binary_controls_and_bounds_event_text() -> None:
    binary = sanitize_run_text("visible\x00text")
    assert binary.text == "visibletext"
    assert binary.redactions == 1

    oversized = sanitize_run_text("tool output " * 4000)
    assert len(oversized.text) <= MAX_RUN_EVENT_CHARS
    assert oversized.text.endswith("[TRUNCATED]")
    assert oversized.redactions == 1
    assert MAX_RUN_EVENTS == 500
    assert MAX_NORMALIZED_RUN_CHARS == 1_000_000
