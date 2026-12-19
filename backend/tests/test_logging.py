import io
import json
import logging
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.logging import REDACTED, JsonFormatter, redact
from app.main import create_app


@pytest.fixture
def log_stream() -> Iterator[io.StringIO]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    previous_level = root.level
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    yield stream
    root.removeHandler(handler)
    root.setLevel(previous_level)


def make_logged_client(settings: Settings, stream: io.StringIO) -> TestClient:
    """create_app() reconfigures the root logger, so attach the capture handler afterwards."""
    app = create_app(settings.model_copy(update={"log_level": "INFO"}))
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logging.getLogger().addHandler(handler)
    return TestClient(app)


def lines(stream: io.StringIO) -> list[dict[str, object]]:
    return [json.loads(line) for line in stream.getvalue().splitlines() if line.strip()]


def test_redact_masks_sensitive_keys_recursively() -> None:
    data = {
        "ok": 1,
        "amount_rial": 200000000,
        "nested": {"Authorization": "Bearer abc", "items": [{"password": "x", "id": 5}]},
    }
    assert redact(data) == {
        "ok": 1,
        "amount_rial": REDACTED,
        "nested": {"Authorization": REDACTED, "items": [{"password": REDACTED, "id": 5}]},
    }


def test_extra_fields_are_redacted_in_json_output(log_stream: io.StringIO) -> None:
    logging.getLogger("t").info(
        "event", extra={"amount_rial": 123456, "user_email": "a@b.c", "kind": "x"}
    )
    entry = lines(log_stream)[0]
    assert entry["amount_rial"] == REDACTED
    assert entry["user_email"] == REDACTED
    assert entry["kind"] == "x"
    assert "123456" not in log_stream.getvalue()


def test_exception_message_is_not_logged(log_stream: io.StringIO) -> None:
    try:
        raise ValueError("balance of Ali is 987654321")
    except ValueError:
        logging.getLogger("t").error("failed", exc_info=True)
    output = log_stream.getvalue()
    assert "987654321" not in output
    entry = lines(log_stream)[0]
    assert entry["exc"]["type"] == "ValueError"  # type: ignore[index]


def test_access_log_has_route_but_no_query_string_or_headers(
    settings: Settings, log_stream: io.StringIO
) -> None:
    client = make_logged_client(settings, log_stream)
    client.get(
        "/api/v1/health/live?token=SUPERSECRET&amount=5000",
        headers={"Authorization": "Bearer SUPERSECRET"},
    )
    output = log_stream.getvalue()
    assert "SUPERSECRET" not in output
    request_logs = [e for e in lines(log_stream) if e.get("message") == "request"]
    assert request_logs[-1]["route"] == "/api/v1/health/live"
    assert request_logs[-1]["status"] == 200
    assert request_logs[-1]["request_id"]


def test_unmatched_path_is_not_logged(settings: Settings, log_stream: io.StringIO) -> None:
    client = make_logged_client(settings, log_stream)
    client.get("/private/اطلاعات-حساس")
    assert "اطلاعات-حساس" not in log_stream.getvalue()
