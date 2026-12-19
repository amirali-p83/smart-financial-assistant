"""Structured JSON logging that never writes sensitive or financial values.

Rules (see docs/06-security-threat-model.md, T-13):
* Log events as a short fixed message plus `extra={...}` fields. Never format money,
  names, tokens or user text into the message string.
* Values of sensitive keys are replaced by `[REDACTED]`.
* Exception messages are NOT logged (they can echo user input). Only the exception
  type and the stack frames are logged, unless `include_exc_detail` is enabled
  (development only).
"""

import json
import logging
import sys
import traceback
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from app.core.request_context import request_id_ctx

REDACTED = "[REDACTED]"

SENSITIVE_SUBSTRINGS = (
    "password",
    "secret",
    "token",
    "authorization",
    "cookie",
    "api_key",
    "apikey",
    "amount",
    "balance",
    "rial",
    "toman",
    "email",
    "phone",
    "description",
    "raw_text",
    "transcript",
    "payload",
    "note",
    "iban",
    "card_number",
)

_STANDARD_RECORD_ATTRS = frozenset(
    logging.LogRecord("", 0, "", 0, "", (), None).__dict__.keys() | {"message", "asctime"}
)


def is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in SENSITIVE_SUBSTRINGS)


def redact(value: Any) -> Any:
    """Recursively redact values stored under sensitive keys."""
    if isinstance(value, Mapping):
        return {
            str(key): REDACTED if is_sensitive_key(str(key)) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list | tuple | set):
        return [redact(item) for item in value]
    return value


class JsonFormatter(logging.Formatter):
    def __init__(self, *, include_exc_detail: bool = False) -> None:
        super().__init__()
        self._include_exc_detail = include_exc_detail

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_ctx.get(),
        }
        for key, value in record.__dict__.items():
            if key in _STANDARD_RECORD_ATTRS or key.startswith("_"):
                continue
            entry[key] = REDACTED if is_sensitive_key(key) else redact(value)
        if record.exc_info and record.exc_info[0] is not None:
            exc_type, exc_value, exc_tb = record.exc_info
            exc: dict[str, Any] = {
                "type": exc_type.__name__,
                "frames": [
                    f"{frame.filename}:{frame.lineno} in {frame.name}"
                    for frame in traceback.extract_tb(exc_tb)
                ],
            }
            if self._include_exc_detail:
                exc["detail"] = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
            entry["exc"] = exc
        return json.dumps(entry, ensure_ascii=False, default=str)


def setup_logging(level: str = "INFO", *, include_exc_detail: bool = False) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(include_exc_detail=include_exc_detail))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # Our middleware writes the access log; silence uvicorn's (it logs full URLs).
    logging.getLogger("uvicorn.access").disabled = True
    # HTTP client libraries log full request URLs (query strings may hold sensitive data).
    for noisy in ("httpx", "httpx2", "httpcore", "httpcore2"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
