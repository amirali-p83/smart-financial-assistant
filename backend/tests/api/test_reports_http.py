"""Report endpoints over HTTP, with the worked examples of docs/04-financial-rules.md."""

import pytest

from tests.api.helpers import D, Person, account, category, money_tx, party

pytestmark = pytest.mark.integration
TOMAN = 10


def post_debt(
    me: Person, p: str, direction: str, amount: int, **extra: object
) -> dict[str, object]:
    body = {"party_id": p, "direction": direction, "amount_rial": amount, "issued_on": D, **extra}
    return dict(me.data(me.post("/debts", body), 201)["debt"])


def post_cheque(me: Person, p: str, amount: int, due: str, **extra: object) -> str:
    body = {
        "direction": "issued",
        "party_id": p,
        "cheque_number": f"c{amount}{due}",
        "bank_name": "ملی",
        "amount_rial": amount,
        "due_date": due,
        **extra,
    }
    return str(me.data(me.post("/cheques", body), 201)["cheque"]["id"])


def test_obligations_example_r14(me: Person) -> None:
    supplier = party(me)
    debt = post_debt(me, supplier, "payable", 30_000_000 * TOMAN, due_date="2026-12-20")
    linked = post_cheque(me, supplier, 12_000_000 * TOMAN, "2026-12-10", debt_id=debt["id"])
    loose = post_cheque(me, party(me), 5_000_000 * TOMAN, "2026-12-15")

    report = me.data(me.get("/reports/obligations", params={"until": "2026-12-31"}), 200)
    amounts = {item["id"]: item["amount_rial"] for item in report["items"]}
    assert amounts == {
        linked: 12_000_000 * TOMAN,
        loose: 5_000_000 * TOMAN,
        debt["id"]: 18_000_000 * TOMAN,
    }
    assert report["total_rial"] == 35_000_000 * TOMAN and report["undated_total_rial"] == 0
    assert report["direction"] == "payable"
    early = me.data(me.get("/reports/obligations", params={"until": "2026-12-12"}))
    assert early["total_rial"] == 12_000_000 * TOMAN


def test_obligations_default_cutoff_is_the_end_of_the_current_jalali_month(me: Person) -> None:
    p = party(me)
    inside = post_debt(me, p, "payable", 100, due_date="2026-11-21")  # last day of Aban 1405
    outside = post_debt(me, p, "payable", 200, due_date="2026-11-22")  # first day of Azar
    report = me.data(me.get("/reports/obligations"), 200)
    assert report["until"] == "2026-11-21"
    assert report["total_rial"] == 100
    assert {i["id"] for i in report["items"]} == {inside["id"], outside["id"]}


def test_expected_inflows_use_the_receivable_direction(me: Person) -> None:
    post_debt(me, party(me), "receivable", 700, due_date="2026-11-10")
    post_debt(me, party(me), "payable", 50, due_date="2026-11-10")
    inflow = me.data(
        me.get("/reports/obligations", params={"direction": "receivable", "until": "2026-12-01"})
    )
    assert inflow["total_rial"] == 700 and inflow["direction"] == "receivable"
    assert me.get("/reports/obligations", params={"direction": "sideways"}).status_code == 422


def test_profit_is_not_the_cash_difference_r15(me: Person) -> None:
    cash, bank = account(me, opening=1_000 * TOMAN), account(me)
    sales, credit_sales, purchases = (
        category(me, "income"),
        category(me, "income"),
        category(me, "expense"),
    )
    money_tx(me, "income", cash, sales, 50_000_000 * TOMAN)
    money_tx(me, "expense", cash, purchases, 30_000_000 * TOMAN)
    post_debt(
        me, party(me), "payable", 100_000_000 * TOMAN, origin="loan", principal_account_id=bank
    )
    me.post(
        "/transfers",
        {
            "from_account_id": cash,
            "to_account_id": bank,
            "amount_rial": 10_000_000 * TOMAN,
            "occurred_on": D,
        },
    )
    sale = post_debt(
        me,
        party(me),
        "receivable",
        8_000_000 * TOMAN,
        recognize_in_pnl=True,
        category_id=credit_sales,
    )
    me.post(
        f"/debts/{sale['id']}/settlements",
        {"amount_rial": 8_000_000 * TOMAN, "account_id": cash, "paid_on": D},
    )

    window = {"from": "2026-10-01", "to": "2026-10-31"}
    pnl = me.data(me.get("/reports/profit-loss", params=window), 200)
    assert (pnl["income_rial"], pnl["expense_rial"], pnl["profit_rial"]) == (
        58_000_000 * TOMAN,
        30_000_000 * TOMAN,
        28_000_000 * TOMAN,
    )
    assert [c["amount_rial"] for c in pnl["income_by_category"]] == [
        50_000_000 * TOMAN,
        8_000_000 * TOMAN,
    ]
    flow = me.data(me.get("/reports/cash-flow", params=window), 200)
    assert flow["net_rial"] == 128_000_000 * TOMAN != pnl["profit_rial"]


def test_monthly_summary_and_series(me: Person) -> None:
    cash, sales, cost = account(me), category(me, "income"), category(me, "expense")
    money_tx(me, "expense", cash, cost, 500, on="2026-10-01")  # Mehr 1405
    money_tx(me, "expense", cash, cost, 512, on="2026-10-24")  # Aban 1405
    money_tx(me, "income", cash, sales, 1_000, on="2026-10-24")

    month = me.data(
        me.get("/reports/monthly", params={"jalali_year": 1405, "jalali_month": 8}), 200
    )
    assert (month["start"], month["end"]) == ("2026-10-23", "2026-11-21")
    assert (month["income_rial"], month["expense_rial"], month["profit_rial"]) == (1_000, 512, 488)
    assert month["expense_change_percent"] == 2 and month["income_change_percent"] is None

    series = me.data(me.get("/reports/income-expense-series", params={"months": 3}), 200)
    assert [(p["jalali_year"], p["jalali_month"]) for p in series] == [
        (1405, 6),
        (1405, 7),
        (1405, 8),
    ]
    assert [p["expense_rial"] for p in series] == [0, 500, 512]
    assert len(me.data(me.get("/reports/income-expense-series"), 200)) == 6  # default


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/reports/monthly", {"jalali_year": 1299, "jalali_month": 1}),
        ("/reports/monthly", {"jalali_year": 1405, "jalali_month": 13}),
        ("/reports/monthly", {"jalali_year": 1405}),
        ("/reports/income-expense-series", {"months": 0}),
        ("/reports/income-expense-series", {"months": 25}),
        ("/reports/cash-flow", {"from": "2026-10-31", "to": "2026-10-01"}),
        ("/reports/cash-flow", {"from": "2015-01-01", "to": "2026-10-01"}),
        ("/reports/profit-loss", {"from": "2026-10-01"}),
        ("/reports/profit-loss", {"from": "nope", "to": "2026-10-01"}),
        ("/reports/obligations", {"until": "31/10/2026"}),
    ],
)
def test_report_parameters_are_validated(me: Person, path: str, params: dict[str, object]) -> None:
    response = me.get(path, params=params)
    assert response.status_code == 422, (path, params)
    assert response.json()["error"]["code"] in {"VALIDATION_ERROR", "INVALID_DATE"}


def test_dashboard_matches_the_individual_reports(me: Person) -> None:
    cash, sales, cost = account(me, opening=1_000), category(me, "income"), category(me, "expense")
    money_tx(me, "income", cash, sales, 700, on="2026-10-24")
    money_tx(me, "expense", cash, cost, 200, on="2026-10-25")
    p = party(me)
    post_debt(me, p, "payable", 400, due_date="2026-11-30")
    post_debt(me, p, "receivable", 900)
    dash = me.data(me.get("/dashboard"), 200)
    month = me.data(
        me.get(
            "/reports/monthly",
            params={"jalali_year": dash["jalali_year"], "jalali_month": dash["jalali_month"]},
        )
    )
    assert dash["month_income_rial"] == month["income_rial"] == 700
    assert dash["month_expense_rial"] == month["expense_rial"] == 200
    assert (
        dash["total_balance_rial"] == 1_500
        and me.data(me.get(f"/accounts/{cash}"))["balance_rial"] == 1_500
    )
    assert (dash["payable_remaining_rial"], dash["receivable_remaining_rial"]) == (400, 900)
    assert [d["due_date"] for d in dash["debts"]] == ["2026-11-30", None]  # dated first
    assert [t["amount_rial"] for t in dash["recent_transactions"]] == [200, 700]
    assert dash["jalali_year"] == 1405 and dash["jalali_month"] == 8
