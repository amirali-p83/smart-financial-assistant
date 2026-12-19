"""TC-27 / INV-05 over HTTP: authentication is required everywhere, and no user can read, change
or reference another user's data (answer: the same 404 as for an id that does not exist)."""

import re
import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

from tests.api.helpers import TODAY, D, Person, account, category, money_tx, party

pytestmark = pytest.mark.integration

PUBLIC = {
    ("GET", "/api/v1/health/live"),
    ("GET", "/api/v1/health/ready"),
    ("POST", "/api/v1/auth/register"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),  # cookie-authenticated, guarded separately
    ("POST", "/api/v1/auth/logout"),
}


def test_tc27_every_route_except_the_public_ones_requires_a_bearer_token(app: FastAPI) -> None:
    client = TestClient(app, raise_server_exceptions=False)
    checked = 0
    # The OpenAPI document lists every operation, including those of nested routers.
    for template, operations in app.openapi()["paths"].items():
        path = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), template)
        for method, operation in operations.items():
            method = method.upper()
            if (method, template) in PUBLIC:
                assert "security" not in operation, f"{method} {template} should be public"
                continue
            assert operation.get("security") == [{"BearerAuth": []}], f"{method} {template}"
            response = client.request(method, path, json={} if method != "GET" else None)
            assert response.status_code == 401, f"{method} {template} -> {response.status_code}"
            assert response.json()["error"]["code"] == "UNAUTHENTICATED"
            checked += 1
    assert checked >= 40  # the whole API surface was exercised


class World:
    """Alice's data: one of everything an id can point to."""

    def __init__(self, alice: Person) -> None:
        self.alice = alice
        self.cash = account(alice, opening=10_000)
        self.other_account = account(alice)
        self.income_cat = category(alice, "income")
        self.expense_cat = category(alice, "expense")
        self.party = party(alice)
        self.tx = money_tx(alice, "income", self.cash, self.income_cat, 100)["transaction"]["id"]
        debt = alice.data(
            alice.post(
                "/debts",
                {
                    "party_id": self.party,
                    "direction": "payable",
                    "amount_rial": 500,
                    "issued_on": D,
                },
            ),
            201,
        )["debt"]
        self.debt = debt["id"]
        paid = alice.data(
            alice.post(
                f"/debts/{self.debt}/settlements",
                {"amount_rial": 100, "account_id": self.cash, "paid_on": D},
            ),
            201,
        )
        self.settlement = paid["settlement"]["id"]
        self.cheque = self._cheque("1", category_id=self.expense_cat)
        self.cleared_cheque = self._cheque("2", category_id=self.income_cat, direction="received")
        alice.post(
            f"/cheques/{self.cleared_cheque}/clear", {"cleared_on": D, "account_id": self.cash}
        )

    def _cheque(self, number: str, **extra: Any) -> str:
        body = {
            "direction": "issued",
            "party_id": self.party,
            "cheque_number": number,
            "bank_name": "ملی",
            "amount_rial": 50,
            "due_date": "2026-12-16",
            **extra,
        }
        return str(self.alice.data(self.alice.post("/cheques", body), 201)["cheque"]["id"])


def attacks(bob: Person, w: World) -> list[tuple[str, str, Any]]:
    """Every operation that takes an id, with Alice's ids. (method, path, body)"""
    mine = account(bob)
    my_cat = category(bob, "income")
    return [
        ("GET", f"/accounts/{w.cash}", None),
        ("PATCH", f"/accounts/{w.cash}", {"name": "hacked"}),
        ("POST", f"/accounts/{w.cash}/archive", None),
        ("PATCH", f"/categories/{w.income_cat}", {"name": "hacked"}),
        ("GET", f"/parties/{w.party}", None),
        ("PATCH", f"/parties/{w.party}", {"name": "hacked"}),
        ("POST", f"/parties/{w.party}/archive", None),
        ("GET", f"/transactions/{w.tx}", None),
        ("POST", f"/transactions/{w.tx}/void", {}),
        ("PATCH", f"/transactions/{w.tx}", {"description": "hacked"}),
        (
            "POST",
            f"/transactions/{w.tx}/replace",
            {
                "kind": "income",
                "amount_rial": 1,
                "account_id": mine,
                "category_id": my_cat,
                "occurred_on": D,
            },
        ),
        ("GET", f"/debts/{w.debt}", None),
        (
            "POST",
            f"/debts/{w.debt}/settlements",
            {"amount_rial": 1, "account_id": mine, "paid_on": D},
        ),
        ("POST", f"/debts/{w.debt}/settlements/{w.settlement}/void", {}),
        ("POST", f"/debts/{w.debt}/cancel", None),
        ("GET", f"/cheques/{w.cheque}", None),
        ("POST", f"/cheques/{w.cheque}/clear", {"cleared_on": D, "account_id": mine}),
        ("POST", f"/cheques/{w.cheque}/bounce", None),
        ("POST", f"/cheques/{w.cheque}/cancel", None),
        ("POST", f"/cheques/{w.cleared_cheque}/revert-clearing", {}),
        # Bob's own operations, but pointing at Alice's records:
        (
            "POST",
            "/transactions",
            {
                "kind": "income",
                "amount_rial": 1,
                "account_id": w.cash,
                "category_id": my_cat,
                "occurred_on": D,
            },
        ),
        (
            "POST",
            "/transactions",
            {
                "kind": "income",
                "amount_rial": 1,
                "account_id": mine,
                "category_id": w.income_cat,
                "occurred_on": D,
            },
        ),
        (
            "POST",
            "/transfers",
            {"from_account_id": mine, "to_account_id": w.cash, "amount_rial": 1, "occurred_on": D},
        ),
        (
            "POST",
            "/debts",
            {"party_id": w.party, "direction": "payable", "amount_rial": 1, "issued_on": D},
        ),
        (
            "POST",
            "/cheques",
            {
                "direction": "issued",
                "party_id": w.party,
                "cheque_number": "9",
                "bank_name": "ملی",
                "amount_rial": 1,
                "due_date": TODAY,
            },
        ),
    ]


def test_tc27_another_users_ids_always_answer_404(me: Person, other: Person) -> None:
    world = World(me)
    for method, path, body in attacks(other, world):
        response = other.request(method, path, json=body)
        assert response.status_code == 404, (
            f"{method} {path}: {response.status_code} {response.text}"
        )
        assert response.json()["error"]["code"] == "NOT_FOUND"


def test_tc27_foreign_and_nonexistent_ids_are_indistinguishable(me: Person, other: Person) -> None:
    world = World(me)
    foreign = other.get(f"/debts/{world.debt}")
    missing = other.get(f"/debts/{uuid.uuid4()}")
    assert foreign.status_code == missing.status_code == 404

    def strip(response: Response) -> dict[str, object]:
        return {**response.json()["error"], "request_id": None}

    assert strip(foreign) == strip(missing)


def test_tc27_nothing_of_the_owner_changed_after_the_attacks(me: Person, other: Person) -> None:
    world = World(me)
    before = {
        "dashboard": me.get("/dashboard").json()["data"],
        "account": me.get(f"/accounts/{world.cash}").json()["data"],
        "debt": me.get(f"/debts/{world.debt}").json()["data"],
        "cheque": me.get(f"/cheques/{world.cheque}").json()["data"],
        "tx": me.get(f"/transactions/{world.tx}").json()["data"],
    }
    for method, path, body in attacks(other, world):
        other.request(method, path, json=body)
    after = {
        "dashboard": me.get("/dashboard").json()["data"],
        "account": me.get(f"/accounts/{world.cash}").json()["data"],
        "debt": me.get(f"/debts/{world.debt}").json()["data"],
        "cheque": me.get(f"/cheques/{world.cheque}").json()["data"],
        "tx": me.get(f"/transactions/{world.tx}").json()["data"],
    }
    assert after == before


def test_tc27_lists_and_reports_only_contain_own_data(me: Person, other: Person) -> None:
    World(me)
    for path in ("/accounts", "/parties", "/debts", "/cheques", "/transactions"):
        body = other.get(path).json()
        assert body["data"] == [] and body["meta"]["total"] == 0, path
    assert len(other.get("/categories").json()["data"]) == 9  # only Bob's own defaults
    dash = other.data(other.get("/dashboard"), 200)
    assert dash["total_balance_rial"] == 0 and dash["recent_transactions"] == []
    assert dash["payable_remaining_rial"] == 0 and dash["upcoming_cheques"] == []
    params = {"from": "2026-01-01", "to": "2026-12-31"}
    assert other.data(other.get("/reports/cash-flow", params=params))["net_rial"] == 0
    assert other.data(other.get("/reports/profit-loss", params=params))["income_rial"] == 0
    assert (
        other.data(other.get("/reports/obligations", params={"until": "2030-01-01"}))["items"] == []
    )
    assert me.data(me.get("/dashboard"))["total_balance_rial"] > 0


def test_a_token_is_bound_to_its_owner(me: Person, other: Person) -> None:
    """Sending Bob's token never exposes Alice's data, even with her ids in the URL."""
    world = World(me)
    assert other.get(f"/accounts/{world.cash}").status_code == 404
    assert me.get(f"/accounts/{world.cash}").status_code == 200
