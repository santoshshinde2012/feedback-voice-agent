"""Logging setup that redacts API keys if one is ever interpolated into a message."""

import logging
import re
from contextvars import ContextVar
from typing import cast

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


class LogWithRequestId(logging.LogRecord):
    request_id: str


_SECRET = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|api-key\s+\S+|Bearer\s+\S+)",
    re.IGNORECASE,
)


class RedactSecrets(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        cast("LogWithRequestId", record).request_id = request_id_var.get()
        if isinstance(record.msg, str):
            record.msg = _SECRET.sub("[redacted]", record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(
                _SECRET.sub("[redacted]", item) if isinstance(item, str) else item
                for item in record.args
            )
        return True


def configure_logging() -> None:
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(levelname)s %(name)s request_id=%(request_id)s %(message)s",
        )
    redact = RedactSecrets()
    if not any(isinstance(item, RedactSecrets) for item in root.filters):
        root.addFilter(redact)
    for handler in root.handlers:
        if not any(isinstance(item, RedactSecrets) for item in handler.filters):
            handler.addFilter(redact)
