"""R-18 over HTTP: the Idempotency-Key header."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import FastAPI

from tests.api.helpers import D, Person, account, category, money_tx, party

pytestmark = pytest.mark.integration


def tx_body(me: Person, amount: int = 1_000) -> dict[str, object]:
    return {
        "kind": "income",
        "amount_rial": amount,
        "account_id": account(me),
        "category_id": category(me, "income"),
        "occurred_on": D,
    }


def total(me: Person) -> int:
    return int(me.get("/transactions").json()["meta"]["total"])


def test_a_repeated_request_returns_the_same_response_and_books_once(me: Person) -> None:
    body = tx_body(me)
    first = me.post("/transactions", body, key="client-intent-0001")
    second = me.post("/transactions", body, key="client-intent-0001")
    assert first.status_code == second.status_code == 201
    assert first.json()["data"] == second.json()["data"]
    assert total(me) == 1
    acct = body["account_id"]
    assert me.data(me.get(f"/accounts/{acct}"))["balance_rial"] == 1_000


def test_the_same_key_with_another_body_is_a_conflict(me: Person) -> None:
    body = tx_body(me)
    me.post("/transactions", body, key="client-intent-0002")
    again = me.post("/transactions", {**body, "amount_rial": 2_000}, key="client-intent-0002")
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert total(me) == 1


def test_keys_do_not_collide_between_users(me: Person, other: Person) -> None:
    assert me.post("/transactions", tx_body(me), key="shared-key-0003").status_code == 201
    assert other.post("/transactions", tx_body(other), key="shared-key-0003").status_code == 201
    assert total(me) == total(other) == 1


@pytest.mark.parametrize("bad", ["short", "has space in key", "x" * 129, "key/with/slashes"])
def test_malformed_keys_are_rejected(me: Person, bad: str) -> None:
    response = me.post("/transactions", tx_body(me), key=bad)
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "Idempotency-Key"
    assert total(me) == 0


def money_endpoints(me: Person) -> list[tuple[str, object]]:
    cash, other_cash = account(me), account(me)
    cat = category(me, "income")
    tx = money_tx(me, "income", cash, cat, 10)["transaction"]["id"]
    p = party(me)
    debt = me.data(
        me.post(
            "/debts", {"party_id": p, "direction": "payable", "amount_rial": 100, "issued_on": D}
        ),
        201,
    )
    paid = me.data(
        me.post(
            f"/debts/{debt['debt']['id']}/settlements",
            {"amount_rial": 10, "account_id": cash, "paid_on": D},
        ),
        201,
    )
    cheque = me.data(
        me.post(
            "/cheques",
            {
                "direction": "issued",
                "party_id": p,
                "cheque_number": "7",
                "bank_name": "ملی",
                "amount_rial": 5,
                "due_date": "2026-12-16",
                "category_id": category(me, "expense"),
            },
        ),
        201,
    )["cheque"]["id"]
    d = debt["debt"]["id"]
    return [
        ("/transactions", tx_body(me)),
        (
            "/transfers",
            {
                "from_account_id": cash,
                "to_account_id": other_cash,
                "amount_rial": 1,
                "occurred_on": D,
            },
        ),
        (f"/transactions/{tx}/void", {}),
        (f"/transactions/{tx}/replace", tx_body(me)),
        ("/debts", {"party_id": p, "direction": "payable", "amount_rial": 1, "issued_on": D}),
        (f"/debts/{d}/settlements", {"amount_rial": 1, "account_id": cash, "paid_on": D}),
        (f"/debts/{d}/settlements/{paid['settlement']['id']}/void", {}),
        (f"/debts/{d}/cancel", None),
        (
            "/cheques",
            {
                "direction": "issued",
                "party_id": p,
                "cheque_number": "8",
                "bank_name": "ملی",
                "amount_rial": 1,
                "due_date": "2026-12-16",
            },
        ),
        (f"/cheques/{cheque}/clear", {"cleared_on": D, "account_id": cash}),
        (f"/cheques/{cheque}/bounce", None),
        (f"/cheques/{cheque}/cancel", None),
        (f"/cheques/{cheque}/revert-clearing", {}),
    ]


def test_every_money_post_requires_the_header(me: Person) -> None:
    endpoints = money_endpoints(me)
    assert len(endpoints) == 13
    before = total(me)
    for path, body in endpoints:
        response = me.post(path, body, key=False)
        assert response.status_code == 400, path
        assert response.json()["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED", path
    assert total(me) == before  # none of them had any effect


def test_reference_data_does_not_need_the_header(me: Person) -> None:
    for path, body in (
        ("/accounts", {"name": "a", "type": "cash"}),
        ("/categories", {"name": "c", "kind": "income"}),
        ("/parties", {"name": "p", "type": "person"}),
    ):
        assert me.post(path, body, key=False).status_code == 201, path


def test_concurrent_http_requests_with_one_key_book_exactly_once(app: FastAPI, me: Person) -> None:
    body = tx_body(me)
    workers = 8
    barrier = threading.Barrier(workers)

    def attempt(_: int) -> tuple[int, str]:
        browser = Person(app, me.email)
        browser.token = me.token
        barrier.wait()
        response = browser.post("/transactions", body, key="client-intent-race1")
        return response.status_code, response.json()["data"]["transaction"]["id"]

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(attempt, range(workers)))
    assert {code for code, _ in results} == {201}
    assert len({tx_id for _, tx_id in results}) == 1
    assert total(me) == 1
    assert str(uuid.UUID(results[0][1])) == results[0][1]
