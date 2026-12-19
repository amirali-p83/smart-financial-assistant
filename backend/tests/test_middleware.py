from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.middleware import route_template
from app.main import create_app


def test_route_template_hides_path_parameter_values(settings: Settings) -> None:
    captured: list[str] = []
    app: FastAPI = create_app(settings)

    @app.get("/_test/items/{item_id}/lines/{line_id}")
    def item(item_id: str, line_id: str) -> dict[str, str]:
        return {"ok": item_id + line_id}

    @app.middleware("http")
    async def spy(request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        captured.append(route_template(request.scope))
        return response

    TestClient(app).get("/_test/items/abc-123/lines/9")
    assert captured == ["/_test/items/{item_id}/lines/{line_id}"]
