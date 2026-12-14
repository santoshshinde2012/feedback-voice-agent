"""Structured request logs with credential filtering for the application process."""

import json
import logging
import os
import re
from contextvars import ContextVar
from typing import cast

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_SECRET = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|(?:x-)?api[-_]key[\s:=]+\S+|Bearer\s+\S+)",
    re.IGNORECASE,
)
_KEYS = ("OPENAI_API_KEY", "KRISP_API_KEY", "KRISP_VIVA_API_KEY")


class LogWithRequestId(logging.LogRecord):
    request_id: str


def redact(text: str) -> str:
    for name in _KEYS:
        secret = os.environ.get(name, "").strip()
        if secret:
            text = text.replace(secret, "[redacted]")
    return _SECRET.sub("[redacted]", text)


class RedactSecrets(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        cast("LogWithRequestId", record).request_id = redact(request_id_var.get())
        # Format first so a pattern such as "Bearer %s" cannot consume a placeholder.
        message = record.getMessage()
        safe = redact(message)
        if safe != message:
            record.msg = safe
            record.args = ()
        # Exception strings may contain raw provider replies or private user text.
        if record.exc_info and record.exc_info[0]:
            record.msg = f"{safe} error_type={record.exc_info[0].__name__}"
            record.args = ()
            record.exc_info = None
            record.exc_text = None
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
