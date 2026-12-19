"""CRUD, filters, pagination and validation of the resource endpoints."""

import uuid

import pytest

from tests.api.helpers import TODAY, D, Person, account, balance, category, money_tx, party

pytestmark = pytest.mark.integration


# ------------------------------------------------------------------- accounts
def test_account_lifecycle(me: Person) -> None:
    created = me.data(
        me.post("/accounts", {"name": "صندوق", "type": "cash", "opening_balance_rial": 500}), 201
    )
    assert (created["balance_rial"], created["is_archived"]) == (500, False)
    dup = me.post("/accounts", {"name": "صندوق", "type": "bank"})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "DUPLICATE_NAME"

    renamed = me.data(me.patch(f"/accounts/{created['id']}", {"name": "صندوق اصلی"}), 200)
    assert renamed["name"] == "صندوق اصلی" and renamed["type"] == "cash"
    assert me.data(me.patch(f"/accounts/{created['id']}", {"type": "bank"}), 200)["type"] == "bank"

    archived = me.data(me.post(f"/accounts/{created['id']}/archive"), 200)
    assert archived["is_archived"] is True
    assert me.get("/accounts").json()["data"] == []
    assert len(me.get("/accounts", params={"include_archived": True}).json()["data"]) == 1
    cat = category(me, "income")
    rejected = me.post(
        "/transactions",
        {
            "kind": "income",
            "amount_rial": 1,
            "account_id": created["id"],
            "category_id": cat,
            "occurred_on": D,
        },
    )
    assert rejected.status_code == 422 and rejected.json()["error"]["code"] == "ACCOUNT_ARCHIVED"


def test_pagination_meta_and_slicing(me: Person) -> None:
    ids = [account(me, f"حساب {i}") for i in range(5)]
    page2 = me.get("/accounts", params={"page": 2, "page_size": 2}).json()
    assert [a["id"] for a in page2["data"]] == ids[2:4]
    assert (page2["meta"]["page"], page2["meta"]["page_size"], page2["meta"]["total"]) == (2, 2, 5)
    last = me.get("/accounts", params={"page": 3, "page_size": 2}).json()
    assert len(last["data"]) == 1
    assert me.get("/accounts", params={"page": 9, "page_size": 2}).json()["data"] == []
    for bad in ({"page": 0}, {"page_size": 0}, {"page_size": 101}, {"page": "x"}):
        response = me.get("/accounts", params=bad)
        assert response.status_code == 422, bad
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"


# ----------------------------------------------------------------- categories
def test_categories(me: Person) -> None:
    incomes = me.get("/categories", params={"kind": "income"}).json()
    assert {c["name"] for c in incomes["data"]} == {"فروش", "سایر درآمدها"}
    system = incomes["data"][0]
    refused = me.patch(f"/categories/{system['id']}", {"name": "x"})
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "SYSTEM_CATEGORY"

    mine = me.data(me.post("/categories", {"name": "اینترنت", "kind": "expense"}), 201)
    assert me.data(me.patch(f"/categories/{mine['id']}", {"name": "اینترنت و تلفن"}), 200)[
        "name"
    ] == ("اینترنت و تلفن")
    assert me.post("/categories", {"name": "اینترنت و تلفن", "kind": "expense"}).status_code == 409
    assert me.get("/categories", params={"kind": "bogus"}).status_code == 422


# -------------------------------------------------------------------- parties
def test_parties(me: Person) -> None:
    created = me.data(
        me.post(
            "/parties",
            {"name": "آقای محمدی", "type": "person", "phone": "0912", "note": "مشتری قدیمی"},
        ),
        201,
    )
    pid = created["id"]
    assert me.data(me.patch(f"/parties/{pid}", {"name": "محمد محمدی"}), 200)["phone"] == "0912"
    cleared = me.data(me.patch(f"/parties/{pid}", {"phone": None}), 200)
    assert cleared["phone"] is None and cleared["note"] == "مشتری قدیمی"
    me.post(
        "/debts", {"party_id": pid, "direction": "receivable", "amount_rial": 900, "issued_on": D}
    )
    me.post("/debts", {"party_id": pid, "direction": "payable", "amount_rial": 250, "issued_on": D})
    detail = me.data(me.get(f"/parties/{pid}"), 200)
    assert (detail["receivable_remaining_rial"], detail["payable_remaining_rial"]) == (900, 250)
    assert [p["id"] for p in me.get("/parties", params={"type": "person"}).json()["data"]] == [pid]
    me.data(me.post(f"/parties/{pid}/archive"), 200)
    assert me.get("/parties").json()["data"] == []


# --------------------------------------------------------------- transactions
def test_transaction_lifecycle_and_filters(me: Person) -> None:
    cash, bank = account(me), account(me)
    sales, rent = category(me, "income"), category(me, "expense")
    income = money_tx(me, "income", cash, sales, 1_000, on="2026-10-10")
    money_tx(me, "expense", bank, rent, 300, on="2026-10-18")
    transfer = me.data(
        me.post(
            "/transfers",
            {"from_account_id": cash, "to_account_id": bank, "amount_rial": 200, "occurred_on": D},
        ),
        201,
    )
    assert sorted(e["amount_rial"] for e in transfer["transaction"]["entries"]) == [-200, 200]
    assert (balance(me, cash), balance(me, bank)) == (800, -100)

    everything = me.get("/transactions").json()
    assert everything["meta"]["total"] == 3
    assert [t["occurred_on"] for t in everything["data"]] == [
        "2026-10-20",
        "2026-10-18",
        "2026-10-10",
    ]
    assert me.get("/transactions", params={"kind": "expense"}).json()["meta"]["total"] == 1
    assert me.get("/transactions", params={"account_id": cash}).json()["meta"]["total"] == 2
    assert me.get("/transactions", params={"from": "2026-10-15"}).json()["meta"]["total"] == 2
    assert me.get("/transactions", params={"to": "2026-10-15"}).json()["meta"]["total"] == 1
    paged = me.get("/transactions", params={"page_size": 2, "page": 2}).json()
    assert (len(paged["data"]), paged["meta"]["total"], paged["meta"]["page"]) == (1, 3, 2)

    tx_id = income["transaction"]["id"]
    assert me.data(me.get(f"/transactions/{tx_id}"), 200)["amount_rial"] == 1_000
    patched = me.data(me.patch(f"/transactions/{tx_id}", {"description": "فروش روز"}), 200)
    assert patched["transaction"]["description"] == "فروش روز"

    replaced = me.data(
        me.post(
            f"/transactions/{tx_id}/replace",
            {
                "kind": "income",
                "amount_rial": 1_200,
                "account_id": cash,
                "category_id": sales,
                "occurred_on": "2026-10-10",
            },
        ),
        200,
    )
    assert replaced["transaction"]["amount_rial"] == 1_200 and replaced["reversal"] is not None
    assert balance(me, cash) == 1_000  # 1200 - 200 transferred out

    voided = me.data(
        me.post(f"/transactions/{replaced['transaction']['id']}/void", {"reason": "x"}), 200
    )
    assert voided["transaction"]["status"] == "voided"
    assert me.get("/transactions").json()["meta"]["total"] == 2
    assert me.get("/transactions", params={"include_voided": True}).json()["meta"]["total"] == 6
    again = me.post(f"/transactions/{replaced['transaction']['id']}/void", {})
    assert again.status_code == 409 and again.json()["error"]["code"] == "ALREADY_VOIDED"


def test_voiding_without_a_body_is_allowed(me: Person) -> None:
    tx = money_tx(me, "income", account(me), category(me, "income"), 10)["transaction"]["id"]
    assert me.post(f"/transactions/{tx}/void").status_code == 200


def test_settlement_transactions_cannot_be_voided_through_the_ledger(me: Person) -> None:
    cash = account(me)
    debt = me.data(
        me.post(
            "/debts",
            {"party_id": party(me), "direction": "payable", "amount_rial": 100, "issued_on": D},
        ),
        201,
    )["debt"]
    paid = me.data(
        me.post(
            f"/debts/{debt['id']}/settlements",
            {"amount_rial": 50, "account_id": cash, "paid_on": D},
        ),
        201,
    )
    refused = me.post(f"/transactions/{paid['transaction']['id']}/void", {})
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "CANNOT_VOID_DIRECTLY"
    ok = me.data(
        me.post(f"/debts/{debt['id']}/settlements/{paid['settlement']['id']}/void", {}), 200
    )
    assert ok["debt"]["remaining_rial"] == 100


# ---------------------------------------------------------------- debts/cheques
def test_debt_listing_filters_and_cancel(me: Person) -> None:
    p = party(me)
    late = me.data(
        me.post(
            "/debts",
            {
                "party_id": p,
                "direction": "payable",
                "amount_rial": 10,
                "issued_on": D,
                "due_date": "2026-12-01",
            },
        ),
        201,
    )["debt"]
    soon = me.data(
        me.post(
            "/debts",
            {
                "party_id": p,
                "direction": "receivable",
                "amount_rial": 20,
                "issued_on": D,
                "due_date": "2026-11-01",
            },
        ),
        201,
    )["debt"]
    assert [d["id"] for d in me.get("/debts").json()["data"]] == [soon["id"], late["id"]]
    assert [d["id"] for d in me.get("/debts", params={"direction": "payable"}).json()["data"]] == [
        late["id"]
    ]
    assert [
        d["id"] for d in me.get("/debts", params={"due_before": "2026-11-15"}).json()["data"]
    ] == [soon["id"]]
    cancelled = me.data(me.post(f"/debts/{late['id']}/cancel"), 200)
    assert cancelled["debt"]["status"] == "cancelled"
    assert [d["id"] for d in me.get("/debts", params={"status": "cancelled"}).json()["data"]] == [
        late["id"]
    ]
    again = me.post(f"/debts/{late['id']}/cancel")
    assert again.status_code == 409 and again.json()["error"]["code"] == "INVALID_STATE_TRANSITION"


def cheque_body(p: str, number: str, **extra: object) -> dict[str, object]:
    return {
        "direction": "issued",
        "party_id": p,
        "cheque_number": number,
        "bank_name": "ملی",
        "amount_rial": 100,
        "due_date": "2026-12-16",
        **extra,
    }


def test_cheque_state_machine_over_http(me: Person) -> None:
    p, bank, cat = party(me), account(me), category(me, "expense")
    cheque = me.data(me.post("/cheques", cheque_body(p, "1", category_id=cat)), 201)["cheque"]
    assert me.data(me.get(f"/cheques/{cheque['id']}"), 200)["status"] == "pending"
    assert me.data(me.post(f"/cheques/{cheque['id']}/bounce"), 200)["cheque"]["status"] == "bounced"
    for action, body in (
        ("clear", {"cleared_on": D, "account_id": bank}),
        ("bounce", None),
        ("cancel", None),
    ):
        response = me.post(f"/cheques/{cheque['id']}/{action}", body)
        assert response.status_code == 409, action
        error = response.json()["error"]
        assert error["code"] == "INVALID_STATE_TRANSITION"
        assert error["details"][0]["from"] == "bounced"
    dup = me.post("/cheques", cheque_body(p, "1"))
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "DUPLICATE_CHEQUE"
    other = me.data(me.post("/cheques", cheque_body(p, "2", due_date="2026-11-01")), 201)["cheque"]
    assert [c["id"] for c in me.get("/cheques").json()["data"]] == [other["id"], cheque["id"]]
    assert [c["id"] for c in me.get("/cheques", params={"status": "bounced"}).json()["data"]] == [
        cheque["id"]
    ]
    assert me.get("/cheques", params={"direction": "received"}).json()["data"] == []
    assert me.get("/cheques", params={"due_before": "2026-11-15"}).json()["meta"]["total"] == 1


# ------------------------------------------------------------------ validation
@pytest.mark.parametrize("amount", [1.5, "100", True, None, [1]])
def test_amounts_must_be_integers(me: Person, amount: object) -> None:
    body = {
        "kind": "income",
        "amount_rial": amount,
        "account_id": account(me),
        "category_id": category(me, "income"),
        "occurred_on": D,
    }
    response = me.post("/transactions", body)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR" and error["details"][0]["field"] == "amount_rial"
    assert me.get("/transactions").json()["meta"]["total"] == 0


def test_request_bodies_are_strict(me: Person) -> None:
    cash, cat = account(me), category(me, "income")
    base = {
        "kind": "income",
        "amount_rial": 5,
        "account_id": cash,
        "category_id": cat,
        "occurred_on": D,
    }
    cases = {
        "unknown field": {**base, "user_id": str(uuid.uuid4())},
        "bad date": {**base, "occurred_on": "20-10-2026"},
        "bad uuid": {**base, "account_id": "not-a-uuid"},
        "bad kind": {**base, "kind": "transfer"},
        "missing field": {k: v for k, v in base.items() if k != "category_id"},
    }
    for name, body in cases.items():
        response = me.post("/transactions", body)
        assert response.status_code == 422, name
        assert response.json()["error"]["code"] == "VALIDATION_ERROR", name
    assert me.post("/transactions", None).status_code == 422  # no body at all


def test_malformed_ids_in_the_path_are_validation_errors(me: Person) -> None:
    response = me.get("/accounts/not-a-uuid")
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "account_id"


def test_the_future_is_refused_with_a_domain_code(me: Person) -> None:
    body = {
        "kind": "income",
        "amount_rial": 5,
        "account_id": account(me),
        "category_id": category(me, "income"),
        "occurred_on": "2026-10-27",
    }
    response = me.post("/transactions", body)
    assert (
        response.status_code == 422
        and response.json()["error"]["code"] == "FUTURE_DATE_NOT_ALLOWED"
    )
    assert TODAY == "2026-10-26"


def test_every_response_has_a_request_id_in_header_and_body(me: Person) -> None:
    ok = me.get("/accounts")
    bad = me.get("/accounts/not-a-uuid")
    for response in (ok, bad):
        rid = response.headers["x-request-id"]
        body = response.json()
        assert (body["meta"] if "meta" in body else body["error"])["request_id"] == rid
