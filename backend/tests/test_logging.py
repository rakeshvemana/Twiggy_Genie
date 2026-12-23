"""Structured logging and secret redaction."""

from __future__ import annotations

import json
import logging

import pytest

from app.core.logging import REDACTED, JsonFormatter, configure_logging, redact, request_id_var

SECRET = "sk-live-0123456789abcdef"


@pytest.mark.parametrize(
    ("text", "leak"),
    [
        ("Authorization: Bearer eyJhbGciOi.payload.sig", "eyJhbGciOi"),
        ("headers={'authorization': 'Bearer abcdef123456'}", "abcdef123456"),
        ("connecting to postgresql://twiggy:hunter2secret@db:5432/app", "hunter2secret"),
        ("psycopg.OperationalError for postgres://u:p4ssw0rd!@h/db", "p4ssw0rd"),
        ("GEMINI_API_KEY=AIzaSyFAKEKEYVALUE12345", "AIzaSyFAKEKEYVALUE12345"),
        ('{"password": "correct horse battery"}', "correct"),
        ("api_key: supersecretvalue", "supersecretvalue"),
        ("jwt_secret='abc123def456ghi789'", "abc123def456ghi789"),
        ("Basic dXNlcjpwYXNzd29yZA==", "dXNlcjpwYXNzd29yZA"),
    ],
)  # fmt: skip
def test_secret_shapes_are_redacted(text: str, leak: str) -> None:
    out = redact(text)
    assert leak not in out
    assert REDACTED in out


def test_exact_configured_secrets_are_scrubbed_anywhere() -> None:
    out = redact(f"value was {SECRET} and again {SECRET}", [SECRET])
    assert SECRET not in out
    assert out.count(REDACTED) == 2


def test_trivially_short_secrets_do_not_mangle_logs() -> None:
    assert redact("the cat sat", ["a"]) == "the cat sat"


def test_ordinary_text_is_untouched() -> None:
    text = "order D0001 x2 for user 42 total 686"
    assert redact(text) == text


def test_json_formatter_emits_one_valid_json_line_with_extras() -> None:
    record = logging.LogRecord("app.x", logging.INFO, __file__, 1, "hello %s", ("world",), None)
    record.status = 200
    token = request_id_var.set("req-12345678")
    try:
        line = JsonFormatter().format(record)
    finally:
        request_id_var.reset(token)
    data = json.loads(line)
    assert "\n" not in line
    assert data["message"] == "hello world"
    assert data["level"] == "INFO"
    assert data["status"] == 200
    assert data["request_id"] == "req-12345678"


def test_configured_logger_redacts_messages_and_exceptions(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging("INFO", [SECRET])
    log = logging.getLogger("tests.redaction")
    try:
        raise RuntimeError(f"connection failed: postgresql://u:dbpass-999@h/db {SECRET}")
    except RuntimeError:
        log.error("failed with token=%s", SECRET, exc_info=True)
    out = capsys.readouterr().out
    assert out
    for leaked in (SECRET, "dbpass-999"):
        assert leaked not in out
    json.loads(out.strip().splitlines()[-1])  # still valid JSON after redaction


def test_configure_logging_is_idempotent() -> None:
    configure_logging("INFO")
    configure_logging("INFO")
    ours = [h for h in logging.getLogger().handlers if getattr(h, "_twiggy", False)]
    assert len(ours) == 1


def test_http_client_loggers_are_quietened() -> None:
    configure_logging("DEBUG")
    assert logging.getLogger("httpx").level >= logging.WARNING
