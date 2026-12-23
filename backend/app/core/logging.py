"""Structured (JSON) logging with secret redaction.

Design rules:
  * one JSON object per line on stdout (what Docker and Render collect);
  * never log request headers or bodies, so `Authorization` values cannot leak;
  * a filter scrubs known secret values and common secret shapes from every record,
    as a second line of defence if a secret ends up in a message or exception text.
"""

from __future__ import annotations

import contextvars
import json
import logging
import re
import sys
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

REDACTED = "[REDACTED]"

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)

# (pattern, replacement) pairs for secret *shapes*; exact secret values are handled separately.
_SHAPES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{6,}"), rf"\1 {REDACTED}"),
    (re.compile(r"(?i)(authorization['\"]?\s*[:=]\s*['\"]?)[^'\",\s}]+"), rf"\1{REDACTED}"),
    # scheme://user:password@host  ->  scheme://user:[REDACTED]@host
    (re.compile(r"(?i)([a-z][a-z0-9+.-]*://[^\s:/@]+:)[^\s@/]+(@)"), rf"\1{REDACTED}\2"),
    (
        # key names *containing* a sensitive word (GEMINI_API_KEY, jwt_secret, access_token, ...);
        # `\b` would not work here because `_` is a word character.
        re.compile(
            r"(?i)([a-z0-9_.-]*(?:password|passwd|secret|api[_-]?key|token)[a-z0-9_.-]*)"
            r"(['\"]?\s*[:=]\s*['\"]?)[^'\",\s&}]+"
        ),
        rf"\1\2{REDACTED}",
    ),
)

_MIN_SECRET_LENGTH_TO_SCRUB = 6  # avoid mangling logs when a "secret" is something trivial


def redact(text: str, secrets: Iterable[str] = ()) -> str:
    """Return `text` with configured secret values and common secret shapes removed."""
    for secret in secrets:
        if len(secret) >= _MIN_SECRET_LENGTH_TO_SCRUB:
            text = text.replace(secret, REDACTED)
    for pattern, replacement in _SHAPES:
        text = pattern.sub(replacement, text)
    return text


class RedactingFilter(logging.Filter):
    """Redacts the fully formatted message and exception text of every record."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._secrets = tuple(secrets)

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage(), self._secrets)
        record.args = None
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = redact(record.exc_text, self._secrets)
        return True


_STANDARD_ATTRS = frozenset(logging.makeLogRecord({}).__dict__) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    """Formats records as single-line JSON, including extra fields passed via `extra=`."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = request_id_var.get()
        if request_id:
            payload["request_id"] = request_id
        for key, value in record.__dict__.items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info and not record.exc_text:
            record.exc_text = self.formatException(record.exc_info)
        if record.exc_text:
            payload["exception"] = record.exc_text
        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(level: str = "INFO", secrets: Iterable[str] = ()) -> None:
    """Install the JSON handler on the root logger (idempotent) and tame noisy loggers."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_twiggy", False):
            root.removeHandler(handler)
    handler = logging.StreamHandler(sys.stdout)
    handler._twiggy = True  # type: ignore[attr-defined]
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RedactingFilter(secrets))
    root.addHandler(handler)
    root.setLevel(level)
    # uvicorn's own access log prints client addresses and full paths; we emit our own
    # request log line (method, path, status, duration) from middleware instead.
    # HTTP client libraries log full request URLs at INFO, and URLs can carry secrets.
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("uvicorn.error").handlers.clear()
    logging.getLogger("uvicorn.error").propagate = True
