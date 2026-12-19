"""HTTP-level test helpers: a controllable clock and a `Person` (own client, cookies, token)."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

PASSWORD = "Correct-Horse-9"
ORIGIN = "http://localhost:5173"
CSRF = {"X-SFA-Client": "web", "Origin": ORIGIN}


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 10, 26, 9, 0, tzinfo=UTC)  # Tehran date: 2026-10-26

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


def unique_email() -> str:
    return f"user-{uuid.uuid4().hex[:10]}@example.com"


class Person:
    """One browser: its own cookie jar and access token."""

    def __init__(self, app: FastAPI, email: str | None = None) -> None:
        self.client = TestClient(app, raise_server_exceptions=False)
        self.email = email or unique_email()
        self.token: str | None = None
        self.user_id: str | None = None

    # -------------------------------------------------------------- session
    def register(self, password: str = PASSWORD, **extra: Any) -> Response:
        return self.client.post(
            "/api/v1/auth/register", json={"email": self.email, "password": password, **extra}
        )

    def login(self, password: str = PASSWORD) -> Response:
        response = self.client.post(
            "/api/v1/auth/login", json={"email": self.email, "password": password}
        )
        if response.status_code == 200:
            self.token = response.json()["data"]["access_token"]
            self.user_id = response.json()["data"]["user"]["id"]
        return response

    def refresh(self, headers: dict[str, str] | None = None) -> Response:
        response = self.client.post("/api/v1/auth/refresh", headers=headers or CSRF)
        if response.status_code == 200:
            self.token = response.json()["data"]["access_token"]
        return response

    def logout(self) -> Response:
        return self.client.post("/api/v1/auth/logout", headers=CSRF)

    @property
    def refresh_cookie(self) -> str | None:
        return self.client.cookies.get("sfa_refresh")

    def set_refresh_cookie(self, value: str | None) -> None:
        assert value is not None
        self.client.cookies.clear()  # a second cookie with the same name would be ambiguous
        self.client.cookies.set("sfa_refresh", value, path="/api/v1/auth")

    # ------------------------------------------------------------- requests
    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        key: str | bool | None = None,
        auth: bool = True,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
    ) -> Response:
        merged = dict(self.headers) if auth else {}
        if method == "POST" and key is not False:
            merged["Idempotency-Key"] = key if isinstance(key, str) else str(uuid.uuid4())
        merged.update(headers or {})
        return self.client.request(
            method, f"/api/v1{path}", json=json, headers=merged, params=params
        )

    def get(self, path: str, **kw: Any) -> Response:
        return self.request("GET", path, **kw)

    def post(self, path: str, json: Any = None, **kw: Any) -> Response:
        return self.request("POST", path, json=json, **kw)

    def patch(self, path: str, json: Any = None, **kw: Any) -> Response:
        return self.request("PATCH", path, json=json, **kw)

    # ---------------------------------------------------------- conveniences
    def data(self, response: Response, expected: int | None = None) -> Any:
        if expected is not None:
            assert response.status_code == expected, response.text
        return response.json()["data"]


PersonFactory = Callable[..., Person]


# ------------------------------------------------------------ resource builders
D = "2026-10-20"  # a past day; the fixed clock says today is 2026-10-26 (Tehran)
TODAY = "2026-10-26"
AZAR_25 = "2026-12-16"


def account(p: Person, name: str | None = None, opening: int = 0, type_: str = "cash") -> str:
    body = {
        "name": name or f"حساب {uuid.uuid4().hex[:6]}",
        "type": type_,
        "opening_balance_rial": opening,
    }
    return str(p.data(p.post("/accounts", body), 201)["id"])


def category(p: Person, kind: str, name: str | None = None) -> str:
    body = {"name": name or f"دسته {uuid.uuid4().hex[:6]}", "kind": kind}
    return str(p.data(p.post("/categories", body), 201)["id"])


def party(p: Person, name: str | None = None) -> str:
    body = {"name": name or f"شخص {uuid.uuid4().hex[:6]}", "type": "company"}
    return str(p.data(p.post("/parties", body), 201)["id"])


def money_tx(
    p: Person, kind: str, acct: str, cat: str, amount: int, on: str = D, **extra: Any
) -> dict[str, Any]:
    body = {
        "kind": kind,
        "amount_rial": amount,
        "account_id": acct,
        "category_id": cat,
        "occurred_on": on,
        **extra,
    }
    return dict(p.data(p.post("/transactions", body), 201))


def balance(p: Person, acct: str) -> int:
    return int(p.data(p.get(f"/accounts/{acct}"), 200)["balance_rial"])
