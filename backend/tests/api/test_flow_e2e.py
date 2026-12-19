"""The complete scenario of docs §9, end to end over HTTP and real PostgreSQL:
register → log in → record a cheque → see it on the dashboard → clear it → dashboard updates."""

import pytest

from tests.api.helpers import AZAR_25, TODAY, Person, account, balance, category, party

pytestmark = pytest.mark.integration

TOMAN = 10


def test_cheque_from_form_to_dashboard(me: Person) -> None:
    bank = account(me, "بانک ملی", opening=100_000_000 * TOMAN, type_="bank")
    rent = category(me, "expense", "اجاره مغازه")
    landlord = party(me, "شرکت میهن")

    empty = me.data(me.get("/dashboard"), 200)
    assert empty["total_balance_rial"] == 100_000_000 * TOMAN
    assert empty["upcoming_cheques"] == [] and empty["recent_transactions"] == []
    assert empty["today"] == TODAY and empty["today_jalali"] == "1405/08/04"

    # "یک چک ۲۰ میلیون تومانی برای شرکت میهن به تاریخ ۲۵ آذر ۱۴۰۵ ثبت کن."
    created = me.data(
        me.post(
            "/cheques",
            {
                "direction": "issued",
                "party_id": landlord,
                "cheque_number": "123456",
                "bank_name": "ملی",
                "amount_rial": 20_000_000 * TOMAN,
                "due_date": AZAR_25,
                "category_id": rent,
                "account_id": bank,
            },
        ),
        201,
    )["cheque"]
    assert created["status"] == "pending"

    pending = me.data(me.get("/dashboard"), 200)
    assert pending["total_balance_rial"] == 100_000_000 * TOMAN  # a pending cheque moves no money
    [upcoming] = pending["upcoming_cheques"]
    assert upcoming["cheque"]["id"] == created["id"]
    assert upcoming["days_until"] == 51  # 2026-10-26 → 2026-12-16
    assert (
        me.data(me.get("/reports/obligations", params={"until": "2026-12-31"}), 200)["total_rial"]
        == 20_000_000 * TOMAN
    )

    cleared = me.data(
        me.post(f"/cheques/{created['id']}/clear", {"cleared_on": TODAY, "account_id": bank}), 200
    )
    assert cleared["cheque"]["status"] == "cleared"
    assert balance(me, bank) == 80_000_000 * TOMAN

    after = me.data(me.get("/dashboard"), 200)
    assert after["total_balance_rial"] == 80_000_000 * TOMAN
    assert after["month_expense_rial"] == 20_000_000 * TOMAN
    assert after["expense_change_percent"] is None  # no spending last month
    assert after["upcoming_cheques"] == []
    [latest] = after["recent_transactions"]
    assert (latest["kind"], latest["amount_rial"]) == ("expense", 20_000_000 * TOMAN)
    assert latest["occurred_on_jalali"] == "1405/08/04"

    reverted = me.data(
        me.post(f"/cheques/{created['id']}/revert-clearing", {"reason": "اشتباه"}), 200
    )
    assert reverted["cheque"]["status"] == "pending"
    back = me.data(me.get("/dashboard"), 200)
    assert back["total_balance_rial"] == 100_000_000 * TOMAN and back["month_expense_rial"] == 0
    assert len(back["upcoming_cheques"]) == 1


def test_debt_from_form_to_dashboard(me: Person) -> None:
    cash = account(me, opening=50_000_000 * TOMAN)
    supplier = party(me, "شرکت پخش")
    debt = me.data(
        me.post(
            "/debts",
            {
                "party_id": supplier,
                "direction": "payable",
                "amount_rial": 30_000_000 * TOMAN,
                "issued_on": "2026-10-20",
                "due_date": "2026-12-01",
            },
        ),
        201,
    )["debt"]
    summary = me.data(me.get("/dashboard"), 200)
    assert summary["payable_remaining_rial"] == 30_000_000 * TOMAN
    assert summary["receivable_remaining_rial"] == 0
    assert [d["id"] for d in summary["debts"]] == [debt["id"]]
    assert (
        me.data(me.get(f"/parties/{supplier}"), 200)["payable_remaining_rial"] == 30_000_000 * TOMAN
    )

    paid = me.data(
        me.post(
            f"/debts/{debt['id']}/settlements",
            {"amount_rial": 10_000_000 * TOMAN, "account_id": cash, "paid_on": TODAY},
        ),
        201,
    )
    assert (
        paid["debt"]["remaining_rial"] == 20_000_000 * TOMAN and paid["debt"]["status"] == "partial"
    )
    assert balance(me, cash) == 40_000_000 * TOMAN
    assert me.data(me.get("/dashboard"))["payable_remaining_rial"] == 20_000_000 * TOMAN

    detail = me.data(me.get(f"/debts/{debt['id']}"), 200)
    assert len(detail["settlements"]) == 1
    over = me.post(
        f"/debts/{debt['id']}/settlements",
        {"amount_rial": 30_000_000 * TOMAN, "account_id": cash, "paid_on": TODAY},
    )
    assert over.status_code == 422 and over.json()["error"]["code"] == "OVERPAYMENT"
    assert over.json()["error"]["details"][0]["remaining_rial"] == 20_000_000 * TOMAN
