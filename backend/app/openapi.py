"""Deterministic OpenAPI export, used to generate the frontend's TypeScript types.

`backend/openapi.json` is committed; a test fails when it is out of date, so the frontend can
never be built against a stale contract (docs/05-api-contract.md).
"""

import json
from pathlib import Path

from app.core.config import Settings
from app.main import create_app

OPENAPI_PATH = Path(__file__).resolve().parent.parent / "openapi.json"


def build_openapi_json() -> str:
    # No connection is opened: the engine and Redis client are lazy.
    app = create_app(Settings(app_env="test", log_level="ERROR", docs_enabled=True))
    spec = app.openapi()
    return json.dumps(spec, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    OPENAPI_PATH.write_text(build_openapi_json(), encoding="utf-8")
    print(f"wrote {OPENAPI_PATH}")  # noqa: T201
