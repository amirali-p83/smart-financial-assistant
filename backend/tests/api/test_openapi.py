"""The API contract: documentation, security scheme, stable operation ids, committed spec."""

import json
from collections import Counter

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.openapi import OPENAPI_PATH, build_openapi_json


def test_the_committed_openapi_file_is_up_to_date() -> None:
    """If this fails run `uv run python -m app.openapi` (and `pnpm gen:api` in the frontend)."""
    assert OPENAPI_PATH.read_text(encoding="utf-8") == build_openapi_json()


def test_operation_ids_are_unique_and_every_operation_is_documented() -> None:
    spec = json.loads(build_openapi_json())
    operations = [op for item in spec["paths"].values() for op in item.values()]
    ids = Counter(op["operationId"] for op in operations)
    assert [i for i, n in ids.items() if n > 1] == []
    assert len(operations) >= 45
    assert all(op.get("tags") for op in operations)
    assert all("200" in op["responses"] or "201" in op["responses"] for op in operations)
    assert spec["components"]["securitySchemes"]["BearerAuth"]["scheme"] == "bearer"


def test_money_is_always_an_integer_in_the_contract() -> None:
    spec = json.loads(build_openapi_json())
    floats = [
        f"{name}.{prop}"
        for name, schema in spec["components"]["schemas"].items()
        for prop, definition in schema.get("properties", {}).items()
        if prop.endswith("_rial") and "number" in json.dumps(definition)
    ]
    assert floats == []  # no *_rial field may be `number` (float)


def test_docs_can_be_switched_off() -> None:
    app = create_app(Settings(app_env="test", docs_enabled=False, log_level="ERROR"))
    client = TestClient(app, raise_server_exceptions=False)
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404
    on = TestClient(create_app(Settings(app_env="test", log_level="ERROR")))
    assert on.get("/openapi.json").status_code == 200
    assert on.get("/docs").status_code == 200
