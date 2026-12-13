"""Logging setup. Secret values are stripped from every record and JSON line."""

import json
import logging
import os
import re
from contextvars import ContextVar
from typing import cast

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_SECRET = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|api-key\s+\S+|Bearer\s+\S+)",
    re.IGNORECASE,
)


class LogWithRequestId(logging.LogRecord):
    request_id: str


def redact(text: str) -> str:
    return _SECRET.sub("[redacted]", text)


class RedactSecrets(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        cast("LogWithRequestId", record).request_id = request_id_var.get()
        if isinstance(record.msg, str):
            record.msg = redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(
                redact(item) if isinstance(item, str) else item for item in record.args
            )
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
            "request_id": getattr(record, "request_id", "-"),
        }
        return json.dumps(payload, separators=(",", ":"))


def configure_logging() -> None:
    style = os.environ.get("LOG_FORMAT", "text").strip().lower()
    root = logging.getLogger()
    if not root.handlers:
        root.addHandler(logging.StreamHandler())
        root.setLevel(logging.INFO)
    formatter: logging.Formatter
    if style == "json":
        formatter = JsonFormatter()
    else:
        formatter = logging.Formatter(
            "%(levelname)s %(name)s request_id=%(request_id)s %(message)s"
        )
    redact_filter = RedactSecrets()
    if not any(isinstance(item, RedactSecrets) for item in root.filters):
        root.addFilter(redact_filter)
    for handler in root.handlers:
        handler.setFormatter(formatter)
        if not any(isinstance(item, RedactSecrets) for item in handler.filters):
            handler.addFilter(redact_filter)
