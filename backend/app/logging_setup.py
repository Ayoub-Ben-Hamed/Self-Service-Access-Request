"""Structured logging: one JSON object per line, a request id on every line, secrets masked.

- `request_id_var` holds the id of the HTTP request being served. The middleware sets it,
  and asyncio copies it into tasks created during the request, so provisioning work
  started by an approval logs with the approval's request id.
- `RedactingFormatter` masks the configured Okta token and anything shaped like an
  authorization header in the final text, including tracebacks. It is a safety net: no
  code logs secrets on purpose, and tests check both layers.
- Request bodies and headers are never logged; the access line has method, path, status
  and duration only.
"""

import json
import logging
import re
from collections.abc import Iterable
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from app.config import Settings

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

REDACTED = "[REDACTED]"
_SECRET_PATTERNS = [
    re.compile(r"(?i)\b(SSWS|Bearer)\s+[^\s\"',;]+"),
    re.compile(
        r"(?i)(authorization|api[_-]?token|access[_-]?token|password)(\"?\s*[:=]\s*\"?)[^\s\"',;}]+"
    ),
]
_HANDLER_MARK = "_access_workflow_handler"

# Attributes every LogRecord has; anything else was passed with `extra=` and is a field.
_STANDARD_ATTRS = set(logging.makeLogRecord({}).__dict__) | {
    "message",
    "asctime",
    "request_id",
    "color_message",  # uvicorn: the same message with ANSI colors
}


class Redactor:
    def __init__(self, secrets: Iterable[str] = ()) -> None:
        # Very short values would mask ordinary words; real tokens are long.
        self.secrets = sorted({s for s in secrets if s and len(s) >= 8}, key=len, reverse=True)

    def __call__(self, text: str) -> str:
        for secret in self.secrets:
            text = text.replace(secret, REDACTED)
        text = _SECRET_PATTERNS[0].sub(lambda m: f"{m.group(1)} {REDACTED}", text)
        return _SECRET_PATTERNS[1].sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", text)


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class RedactingFormatter(logging.Formatter):
    def __init__(self, redactor: Redactor, fmt: str | None = None) -> None:
        super().__init__(fmt)
        self.redact = redactor

    def format(self, record: logging.LogRecord) -> str:
        return self.redact(super().format(record))


class JsonFormatter(RedactingFormatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", request_id_var.get()),
            "msg": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                entry[key] = value
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return self.redact(json.dumps(entry, default=str))


def build_handler(settings: Settings, stream: Any = None) -> logging.Handler:
    secrets = [settings.okta_api_token.get_secret_value()] if settings.okta_api_token else []
    redactor = Redactor(secrets)
    handler = logging.StreamHandler(stream)
    if settings.log_format == "json":
        handler.setFormatter(JsonFormatter(redactor))
    else:
        handler.setFormatter(
            RedactingFormatter(
                redactor, "%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s"
            )
        )
    handler.addFilter(RequestIdFilter())
    setattr(handler, _HANDLER_MARK, True)
    return handler


def configure_logging(settings: Settings, stream: Any = None) -> logging.Handler:
    """Install the app handler on the root logger. Safe to call more than once."""
    root = logging.getLogger()
    for existing in list(root.handlers):
        if getattr(existing, _HANDLER_MARK, False):
            root.removeHandler(existing)
    handler = build_handler(settings, stream)
    root.addHandler(handler)
    root.setLevel(settings.log_level)
    # Route uvicorn's own logs through the same handler. Its access log is replaced by the
    # app's (which leaves out query strings), so it is switched off.
    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    logging.getLogger("uvicorn.access").disabled = True
    # httpx logs every request URL at INFO; the gateway logs what matters itself.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return handler
