from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.config import Settings
from app.core.errors import ConflictError, RateLimitedError
from app.main import create_app


class Payload(BaseModel):
    amount_rial: int


def build_app(settings: Settings) -> FastAPI:
    app = create_app(settings)

    @app.post("/_test/validate")
    def validate(payload: Payload) -> dict[str, int]:
        return {"ok": payload.amount_rial}

    @app.get("/_test/conflict")
    def conflict() -> None:
        raise ConflictError("تعارض", code="ALREADY_VOIDED", details=[{"field": "id"}])

    @app.get("/_test/limited")
    def limited() -> None:
        raise RateLimitedError(headers={"Retry-After": "30"})

    @app.get("/_test/boom")
    def boom() -> None:
        raise RuntimeError("secret-internal-value-12345")

    return app


def make_client(settings: Settings) -> TestClient:
    return TestClient(build_app(settings), raise_server_exceptions=False)


def test_not_found_uses_standard_envelope(settings: Settings) -> None:
    response = make_client(settings).get("/api/v1/nope")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "NOT_FOUND"
    assert error["details"] == []
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_method_not_allowed(settings: Settings) -> None:
    response = make_client(settings).post("/api/v1/health/live")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_validation_error_never_echoes_input(settings: Settings) -> None:
    response = make_client(settings).post("/_test/validate", json={"amount_rial": "SENSITIVE-9876"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"] == [{"field": "amount_rial", "issue": "int_parsing"}]
    assert "SENSITIVE-9876" not in response.text


def test_validation_error_missing_field(settings: Settings) -> None:
    response = make_client(settings).post("/_test/validate", json={})
    assert response.json()["error"]["details"] == [{"field": "amount_rial", "issue": "missing"}]


def test_app_error_custom_code_and_details(settings: Settings) -> None:
    response = make_client(settings).get("/_test/conflict")
    assert response.status_code == 409
    error = response.json()["error"]
    assert (error["code"], error["message"]) == ("ALREADY_VOIDED", "تعارض")
    assert error["details"] == [{"field": "id"}]


def test_rate_limited_sets_retry_after(settings: Settings) -> None:
    response = make_client(settings).get("/_test/limited")
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "30"
    assert response.json()["error"]["code"] == "RATE_LIMITED"


def test_unexpected_error_is_generic_and_has_request_id(settings: Settings) -> None:
    response = make_client(settings).get("/_test/boom")
    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "INTERNAL_ERROR"
    assert "secret-internal-value-12345" not in response.text
    assert error["request_id"]
    assert error["request_id"] == response.headers["X-Request-ID"]
