"""Logging setup that redacts API keys if one is ever interpolated into a message."""

import logging
import re

_SECRET = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|api-key\s+\S+|Bearer\s+\S+)",
    re.IGNORECASE,
)


class RedactSecrets(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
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
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    redact = RedactSecrets()
    root.addFilter(redact)
    for handler in root.handlers:
        handler.addFilter(redact)
