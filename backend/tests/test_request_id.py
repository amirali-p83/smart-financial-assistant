from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_safe_incoming_request_id_is_kept(settings: Settings) -> None:
    client = TestClient(create_app(settings))
    response = client.get("/api/v1/health/live", headers={"X-Request-ID": "trace-abc_12345"})
    assert response.headers["X-Request-ID"] == "trace-abc_12345"


def test_unsafe_incoming_request_id_is_replaced(settings: Settings) -> None:
    client = TestClient(create_app(settings))
    response = client.get("/api/v1/health/live", headers={"X-Request-ID": "bad id <script>"})
    assert response.headers["X-Request-ID"] != "bad id <script>"
    assert len(response.headers["X-Request-ID"]) == 32


def test_cors_preflight_allows_configured_origin_only(settings: Settings) -> None:
    client = TestClient(create_app(settings))
    headers = {
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Idempotency-Key",
    }
    allowed = client.options(
        "/api/v1/health/live", headers={"Origin": "http://localhost:5173", **headers}
    )
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert allowed.headers["access-control-allow-credentials"] == "true"
    assert "X-Request-ID" in allowed.headers
    denied = client.options(
        "/api/v1/health/live", headers={"Origin": "https://evil.example", **headers}
    )
    assert "access-control-allow-origin" not in denied.headers
