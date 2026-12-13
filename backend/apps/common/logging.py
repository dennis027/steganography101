"""Structured JSON logging with secret scrubbing (NFR-OBS-01, NFR-SEC-02)."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from typing import Any

try:
    from datetime import UTC
except ImportError:  # pragma: no cover - Python 3.10 compatibility
    from datetime import timezone

    UTC = timezone.utc  # noqa: UP017 - Python 3.10 compatibility

from .middleware import request_id_var

_SECRET_KEYS = re.compile(r"(pass(word|phrase)?|secret|token|key|authorization|cookie)", re.I)
_SECRET_INLINE = re.compile(
    r"(?i)\b(password|passphrase|secret|token|csrftoken|sessionid)\b(\s*[=:]\s*)([^\s,&;]+)"
)


def scrub(value: Any) -> Any:
    """Recursively redact values whose key names look secret."""
    if isinstance(value, dict):
        return {
            k: ("[REDACTED]" if isinstance(k, str) and _SECRET_KEYS.search(k) else scrub(v))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [scrub(v) for v in value]
    if isinstance(value, str):
        return _SECRET_INLINE.sub(r"\1\2[REDACTED]", value)
    return value


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class SecretScrubFilter(logging.Filter):
    """Format the message first, then redact secrets in the final text.

    Scrubbing the template before formatting could remove ``%s`` placeholders and
    break ``getMessage()``.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - never let logging crash the request
            message = str(record.msg)
        record.msg = scrub(message)
        record.args = None
        return True


class JsonFormatter(logging.Formatter):
    _STD = set(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {"message", "request_id"}

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        extra = {k: v for k, v in record.__dict__.items() if k not in self._STD}
        if extra:
            payload["extra"] = scrub(extra)
        if record.exc_info:
            payload["exc_type"] = record.exc_info[0].__name__ if record.exc_info[0] else None
        return json.dumps(payload, default=str)
