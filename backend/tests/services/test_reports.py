"""Reports: R-14 upcoming obligations, R-15 profit & loss, cash flow, R-16/R-17 monthly."""

import uuid
from datetime import date

import pytest

from app.domain.enums import CategoryKind, ChequeDirection, DebtDirection, DebtOrigin
from app.services.schemas import (
    ClearCheque,
    CreateCheque,
    CreateDebt,
    CreateTransfer,
    SettleDebt,
)
from tests.services.actors import TOMAN, Actor, D

pytestmark = pytest.mark.integration

PAYABLE, RECEIVABLE = DebtDirection.PAYABLE, DebtDirection.RECEIVABLE
ISSUED, RECEIVED = ChequeDirection.ISSUED, ChequeDirection.RECEIVED
END_OF_YEAR = date(2026, 12, 31)


def debt(
    me: Actor,
    amount: int,
    direction: DebtDirection = PAYABLE,
    party: uuid.UUID | None = None,
    due: date | None = None,
    **extra: object,
) -> uuid.UUID:
    fields: dict[str, object] = {
        "party_id": party or me.party(),
        "direction": direction,
        "amount_rial": amount,
        "issued_on": D,
        "due_date": due,
        **extra,
    }
    return me.debts.create_debt(CreateDebt(**fields)).debt.id


def cheque(
    me: Actor,
    amount: int,
    due: date,
    direction: ChequeDirection = ISSUED,
    party: uuid.UUID | None = None,
    debt_id: uuid.UUID | None = None,
) -> uuid.UUID:
    return me.cheques.create_cheque(
        CreateCheque(
            direction=direction,
            party_id=party or me.party(),
            cheque_number=uuid.uuid4().hex[:10],
            bank_name="ملی",
            amount_rial=amount,
            due_date=due,
            debt_id=debt_id,
        )
    ).cheque.id


# ------------------------------------------------------------------ TC-18 / R-14
def test_tc18_linked_cheques_are_not_double_counted(me: Actor) -> None:
    supplier = me.party()
    d = debt(me, 30_000_000 * TOMAN, party=supplier, due=date(2026, 12, 20))
    linked = cheque(me, 12_000_000 * TOMAN, date(2026, 12, 10), party=supplier, debt_id=d)
    loose = cheque(me, 5_000_000 * TOMAN, date(2026, 12, 15))

    report = me.reports.upcoming(PAYABLE, END_OF_YEAR)

    by_id = {item.id: item for item in report.items}
    assert by_id[linked].amount_rial == 12_000_000 * TOMAN
    assert by_id[loose].amount_rial == 5_000_000 * TOMAN
    assert by_id[d].amount_rial == 18_000_000 * TOMAN  # 30M − 12M
    assert report.total_rial == 35_000_000 * TOMAN  # not 47M
    assert report.undated_total_rial == 0
    assert [i.due_date for i in report.items] == sorted(
        i.due_date for i in report.items if i.due_date
    )


def test_tc18_linked_cheques_beyond_the_remaining_debt_are_capped(me: Actor) -> None:
    supplier = me.party()
    d = debt(me, 1_000, party=supplier, due=date(2026, 12, 30))
    first = cheque(me, 700, date(2026, 11, 1), party=supplier, debt_id=d)
    second = cheque(me, 700, date(2026, 11, 2), party=supplier, debt_id=d)
    report = me.reports.upcoming(PAYABLE, END_OF_YEAR)
    amounts = {item.id: item.amount_rial for item in report.items}
    assert amounts == {first: 700, second: 300}  # the debt itself is fully covered
    assert report.total_rial == 1_000


def test_tc18_only_open_items_up_to_the_cutoff_are_counted(me: Actor) -> None:
    supplier = me.party()
    paid = debt(me, 500, party=supplier, due=date(2026, 11, 1))
    bank = me.account(opening=10_000)
    me.debts.settle_debt(paid, SettleDebt(amount_rial=500, account_id=bank, paid_on=D))
    cheque_done = cheque(me, 400, date(2026, 11, 2))
    me.cheques.bounce_cheque(cheque_done)
    cancelled = debt(me, 300, due=date(2026, 11, 3))
    me.debts.cancel_debt(cancelled)
    overdue = debt(
        me, 100, due=date(2026, 9, 1), issued_on=date(2026, 8, 1)
    )  # overdue items are still owed
    later = debt(me, 200, due=date(2027, 3, 1))
    undated = debt(me, 50)

    report = me.reports.upcoming(PAYABLE, END_OF_YEAR)
    ids = {i.id for i in report.items}
    assert overdue in ids and later in ids and undated in ids
    assert not ids & {paid, cheque_done, cancelled}
    assert report.total_rial == 100  # only the overdue one is due by the cutoff
    assert report.undated_total_rial == 50
    assert me.reports.upcoming(PAYABLE, date(2027, 12, 31)).total_rial == 300


def test_tc18_expected_inflows_mirror_the_same_logic(me: Actor) -> None:
    customer = me.party()
    d = debt(me, 1_000, RECEIVABLE, party=customer, due=date(2026, 12, 20))
    cheque(me, 400, date(2026, 12, 1), RECEIVED, party=customer, debt_id=d)
    cheque(me, 90, date(2026, 12, 2), ISSUED)  # an issued cheque is not an inflow
    inflows = me.reports.upcoming(RECEIVABLE, END_OF_YEAR)
    assert inflows.total_rial == 1_000
    assert me.reports.upcoming(PAYABLE, END_OF_YEAR).total_rial == 90


# ------------------------------------------------- TC-19 / TC-20 / R-15 worked example
def test_tc19_profit_is_not_the_cash_difference(me: Actor) -> None:
    cash, bank = me.account(opening=1_000 * TOMAN), me.account()
    sales = me.category(CategoryKind.INCOME, "فروش")
    credit_sales = me.category(CategoryKind.INCOME, "فروش اعتباری")
    purchases = me.category(CategoryKind.EXPENSE, "خرید")

    me.income(50_000_000 * TOMAN, cash, category=sales)
    me.expense(30_000_000 * TOMAN, cash, category=purchases)
    me.debts.create_debt(  # a 100M loan arrives in the bank
        CreateDebt(
            party_id=me.party(),
            direction=PAYABLE,
            amount_rial=100_000_000 * TOMAN,
            issued_on=D,
            origin=DebtOrigin.LOAN,
            principal_account_id=bank,
        )
    )
    me.ledger.create_transfer(
        CreateTransfer(
            from_account_id=cash, to_account_id=bank, amount_rial=10_000_000 * TOMAN, occurred_on=D
        )
    )
    sale = me.debts.create_debt(  # 8M credit sale, recognised as income
        CreateDebt(
            party_id=me.party(),
            direction=RECEIVABLE,
            amount_rial=8_000_000 * TOMAN,
            issued_on=D,
            recognize_in_pnl=True,
            category_id=credit_sales,
        )
    ).debt
    me.debts.settle_debt(  # …and collected in the same month
        sale.id, SettleDebt(amount_rial=8_000_000 * TOMAN, account_id=cash, paid_on=D)
    )

    pnl = me.reports.profit_and_loss(D, D)
    assert pnl.income_rial == 58_000_000 * TOMAN
    assert pnl.expense_rial == 30_000_000 * TOMAN
    assert pnl.profit_rial == 28_000_000 * TOMAN  # R-15 example

    flow = me.reports.cash_flow(D, D)
    assert flow.inflow_rial == 158_000_000 * TOMAN
    assert flow.outflow_rial == 30_000_000 * TOMAN
    assert flow.net_rial == 128_000_000 * TOMAN  # TC-20: transfer neutral, loan counted
    assert flow.net_rial != pnl.profit_rial


def test_tc19_breakdown_by_category_is_sorted_and_named(me: Actor) -> None:
    cash = me.account()
    big = me.category(CategoryKind.EXPENSE, "اجاره")
    small = me.category(CategoryKind.EXPENSE, "قبوض")
    me.expense(100, cash, category=small)
    me.expense(900, cash, category=big)
    me.expense(50, cash, category=big)
    rows = me.reports.profit_and_loss(D, D).expense_by_category
    assert [(r.category_name, r.amount_rial) for r in rows] == [("اجاره", 950), ("قبوض", 100)]


def test_tc19_cancelled_recognised_debts_and_out_of_range_dates_are_excluded(me: Actor) -> None:
    sales = me.category(CategoryKind.INCOME)
    kept = debt(me, 500, RECEIVABLE, recognize_in_pnl=True, category_id=sales)
    dropped = debt(me, 700, RECEIVABLE, recognize_in_pnl=True, category_id=sales)
    me.debts.cancel_debt(dropped)
    assert kept != dropped
    assert me.reports.profit_and_loss(D, D).income_rial == 500
    assert me.reports.profit_and_loss(date(2026, 1, 1), date(2026, 1, 31)).income_rial == 0


def test_tc20_voided_operations_do_not_appear_in_cash_flow(me: Actor) -> None:
    cash = me.account()
    kept = me.income(300, cash).transaction
    voided = me.income(700, cash).transaction
    me.ledger.void_transaction(voided.id)
    flow = me.reports.cash_flow(D, D)
    assert (flow.inflow_rial, flow.net_rial) == (300, 300)
    assert kept.id != voided.id


def test_total_balance_ignores_archived_accounts(me: Actor) -> None:
    keep, drop = me.account(opening=100), me.account(opening=900)
    me.ref.archive_account(drop)
    assert me.reports.total_balance() == me.balance(keep) == 100


# ------------------------------------------------------- TC-21 / R-16 / R-17
def test_tc21_monthly_summary_percent_change(me: Actor) -> None:
    cash = me.account()
    # Mehr 1405 = 2026-09-23 … 2026-10-22; Aban 1405 starts 2026-10-23
    me.expense(500, cash, on=date(2026, 10, 1))
    me.expense(512, cash, on=date(2026, 10, 24))
    me.income(1_000, cash, on=date(2026, 10, 24))

    aban = me.reports.monthly_summary(1405, 8)
    assert (aban.start, aban.end) == (date(2026, 10, 23), date(2026, 11, 21))
    assert aban.expense_rial == 512
    assert aban.expense_change_percent == 2  # (512-500)*100/500 = 2.4 → 2
    assert aban.income_change_percent is None  # no income last month
    assert aban.profit_rial == 488
    assert aban.net_cash_flow_rial == 488


def test_r17_month_boundaries_are_inclusive_and_jalali(me: Actor) -> None:
    cash = me.account()
    me.expense(10, cash, on=date(2026, 10, 22))  # last day of Mehr
    me.expense(20, cash, on=date(2026, 10, 23))  # first day of Aban
    assert me.reports.monthly_summary(1405, 7).expense_rial == 10
    assert me.reports.monthly_summary(1405, 8).expense_rial == 20


def test_monthly_summary_rolls_over_the_year_boundary(me: Actor) -> None:
    cash = me.account()
    me.expense(100, cash, on=date(2026, 3, 10))  # Esfand 1404
    farvardin = me.reports.monthly_summary(1405, 1)
    assert (farvardin.expense_rial, farvardin.expense_change_percent) == (0, -100)
    assert me.reports.monthly_summary(1404, 12).expense_rial == 100


def test_cleared_cheques_flow_into_reports_but_pending_ones_do_not(me: Actor) -> None:
    bank = me.account()
    cat = me.category(CategoryKind.EXPENSE)
    pending = me.cheques.create_cheque(
        CreateCheque(
            direction=ISSUED,
            party_id=me.party(),
            cheque_number="1",
            bank_name="ملی",
            amount_rial=400,
            due_date=date(2026, 12, 1),
            category_id=cat,
        )
    ).cheque
    assert me.reports.cash_flow(D, D).outflow_rial == 0
    me.cheques.clear_cheque(pending.id, ClearCheque(cleared_on=D, account_id=bank))
    assert me.reports.cash_flow(D, D).outflow_rial == 400
    assert me.reports.profit_and_loss(D, D).expense_rial == 400
