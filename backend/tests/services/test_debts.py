"""Debts and settlements: R-09 … R-11, R-20 and invariant INV-02."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from sqlalchemy import func, select

from app.domain.enums import (
    CategoryKind,
    DebtDirection,
    DebtOrigin,
    DebtStatus,
    TransactionKind,
)
from app.domain.errors import Conflict, NotFound, RuleViolation
from app.models import Debt, DebtSettlement
from app.services.schemas import CreateDebt, DebtResult, SettleDebt
from tests.services.actors import TOMAN, Actor, D

pytestmark = pytest.mark.integration

PAYABLE, RECEIVABLE = DebtDirection.PAYABLE, DebtDirection.RECEIVABLE


def new_debt(
    me: Actor,
    amount: int,
    direction: DebtDirection = PAYABLE,
    *,
    party: object | None = None,
    **extra: object,
) -> DebtResult:
    fields: dict[str, object] = {
        "party_id": party or me.party(),
        "direction": direction,
        "amount_rial": amount,
        "issued_on": D,
        **extra,
    }
    return me.debts.create_debt(CreateDebt(**fields))


def settle(me: Actor, debt_id: object, amount: int, account: object, on: date = D) -> DebtResult:
    return me.debts.settle_debt(
        debt_id,  # type: ignore[arg-type]
        SettleDebt(amount_rial=amount, account_id=account, paid_on=on),
    )


def assert_inv02(me: Actor) -> None:
    """INV-02: settled_amount equals the sum of the valid settlements, within [0, original]."""
    debts = me.session.execute(select(Debt).where(Debt.user_id == me.user_id)).scalars().all()
    for debt in debts:
        valid = me.session.execute(
            select(func.coalesce(func.sum(DebtSettlement.amount_rial), 0)).where(
                DebtSettlement.debt_id == debt.id, DebtSettlement.voided_at.is_(None)
            )
        ).scalar_one()
        assert debt.settled_amount_rial == valid
        assert 0 <= debt.settled_amount_rial <= debt.original_amount_rial
    me.session.rollback()


# ------------------------------------------------------------------ TC-10 / R-09
def test_tc10_creating_a_debt_moves_no_money(me: Actor) -> None:
    cash = me.account(opening=1_000 * TOMAN)
    result = new_debt(me, 30_000_000 * TOMAN, PAYABLE)
    assert me.balance(cash) == 1_000 * TOMAN
    assert result.transaction is None
    assert result.debt.remaining_rial == 30_000_000 * TOMAN
    assert result.debt.status == DebtStatus.OPEN
    assert me.reports.profit_and_loss(D, D).expense_rial == 0
    assert me.reports.cash_flow(D, D).net_rial == 0


def test_tc10_borrowing_a_loan_brings_money_in_but_is_not_income(me: Actor) -> None:
    bank = me.account()
    result = new_debt(
        me,
        100_000_000 * TOMAN,
        PAYABLE,
        origin=DebtOrigin.LOAN,
        principal_account_id=bank,
    )
    assert me.balance(bank) == 100_000_000 * TOMAN
    assert result.transaction is not None
    assert result.transaction.kind == TransactionKind.DEBT_PRINCIPAL
    assert result.debt.remaining_rial == 100_000_000 * TOMAN
    pnl = me.reports.profit_and_loss(D, D)
    assert (pnl.income_rial, pnl.expense_rial) == (0, 0)
    assert me.reports.cash_flow(D, D).inflow_rial == 100_000_000 * TOMAN


def test_tc10_lending_money_takes_it_out(me: Actor) -> None:
    cash = me.account(opening=500)
    result = new_debt(me, 200, RECEIVABLE, origin=DebtOrigin.LOAN, principal_account_id=cash)
    assert me.balance(cash) == 300
    assert result.negative_balance_warning is False
    over = new_debt(me, 1_000, RECEIVABLE, origin=DebtOrigin.LOAN, principal_account_id=cash)
    assert over.negative_balance_warning is True


# ---------------------------------------------------------- TC-11 / R-10 example
def test_tc11_partial_then_full_settlement(me: Actor) -> None:
    cash = me.account(opening=100_000_000 * TOMAN)
    debt = new_debt(me, 30_000_000 * TOMAN).debt

    first = settle(me, debt.id, 10_000_000 * TOMAN, cash).debt
    assert (first.remaining_rial, first.status) == (20_000_000 * TOMAN, DebtStatus.PARTIAL)

    last = settle(me, debt.id, 20_000_000 * TOMAN, cash).debt
    assert (last.remaining_rial, last.status) == (0, DebtStatus.SETTLED)

    with pytest.raises(RuleViolation) as error:
        settle(me, debt.id, 1 * TOMAN, cash)
    assert error.value.code == "OVERPAYMENT"
    assert error.value.details[0]["remaining_rial"] == 0
    assert me.balance(cash) == 70_000_000 * TOMAN
    assert_inv02(me)


def test_tc11_overpayment_reports_the_remaining_amount_and_changes_nothing(me: Actor) -> None:
    cash = me.account()
    debt = new_debt(me, 1_000).debt
    with pytest.raises(RuleViolation) as error:
        settle(me, debt.id, 1_001, cash)
    assert error.value.code == "OVERPAYMENT"
    assert error.value.details[0]["remaining_rial"] == 1_000
    assert me.debts.get_debt(debt.id).remaining_rial == 1_000
    assert me.balance(cash) == 0


# --------------------------------------------------------------------- TC-13 / R-11
def test_tc13_paying_a_payable_takes_money_out(me: Actor) -> None:
    cash = me.account(opening=1_000)
    debt = new_debt(me, 600, PAYABLE).debt
    result = settle(me, debt.id, 400, cash)
    assert me.balance(cash) == 600
    assert [e.amount_rial for e in result.transaction.entries] == [-400]  # type: ignore[union-attr]


def test_tc13_collecting_a_receivable_brings_money_in(me: Actor) -> None:
    cash = me.account()
    debt = new_debt(me, 600, RECEIVABLE).debt
    settle(me, debt.id, 250, cash)
    assert me.balance(cash) == 250


# ---------------------------------------------------------------------- TC-09 / R-08
def test_tc09_collecting_a_receivable_is_not_income(me: Actor) -> None:
    cash = me.account()
    debt = new_debt(me, 5_000_000 * TOMAN, RECEIVABLE).debt
    settle(me, debt.id, 4_000_000 * TOMAN, cash)
    assert me.balance(cash) == 4_000_000 * TOMAN
    assert me.reports.profit_and_loss(D, D).income_rial == 0
    assert me.reports.cash_flow(D, D).inflow_rial == 4_000_000 * TOMAN


# --------------------------------------------------------------------------- TC-12
def test_tc12_concurrent_settlements_never_exceed_the_debt(me: Actor) -> None:
    cash = me.account(opening=10_000)
    debt = new_debt(me, 1_000).debt
    workers = 12
    actors = [me.clone() for _ in range(workers)]
    barrier = threading.Barrier(workers)

    def attempt(actor: Actor) -> str:
        barrier.wait()
        try:
            settle(actor, debt.id, 100, cash)
        except RuleViolation as error:
            return error.code
        return "ok"

    with ThreadPoolExecutor(workers) as pool:
        outcomes = list(pool.map(attempt, actors))
    for actor in actors:
        actor.close()

    assert outcomes.count("ok") == 10
    assert outcomes.count("OVERPAYMENT") == 2
    final = me.debts.get_debt(debt.id)
    assert (final.settled_amount_rial, final.status) == (1_000, DebtStatus.SETTLED)
    assert me.balance(cash) == 9_000
    assert_inv02(me)


# ------------------------------------------------------------------- validations
def test_debt_validation_rules(me: Actor) -> None:
    cash = me.account()
    income_cat = me.category(CategoryKind.INCOME)
    expense_cat = me.category(CategoryKind.EXPENSE)

    def expect(code: str, **extra: object) -> None:
        with pytest.raises(RuleViolation) as error:
            new_debt(me, 100, **extra)  # type: ignore[arg-type]
        assert error.value.code == code

    expect("VALIDATION_ERROR", due_date=date(2026, 10, 1))  # due before issued
    expect("CATEGORY_REQUIRED", recognize_in_pnl=True)  # recognised without a category
    expect("CATEGORY_REQUIRED", category_id=expense_cat)  # category without recognition
    expect(
        "LOAN_NOT_IN_PNL", origin=DebtOrigin.LOAN, recognize_in_pnl=True, category_id=expense_cat
    )
    expect(
        "CATEGORY_KIND_MISMATCH", recognize_in_pnl=True, category_id=income_cat
    )  # payable→expense
    expect("VALIDATION_ERROR", principal_account_id=cash)  # principal only for loans
    expect("FUTURE_DATE_NOT_ALLOWED", issued_on=date(2026, 11, 1))
    with pytest.raises(RuleViolation) as error:
        new_debt(me, 0)
    assert error.value.code == "AMOUNT_OUT_OF_RANGE"


def test_settlement_validation_rules(me: Actor) -> None:
    cash = me.account()
    debt = new_debt(me, 500, issued_on=date(2026, 10, 10)).debt
    with pytest.raises(RuleViolation) as error:
        settle(me, debt.id, 100, cash, on=date(2026, 10, 9))
    assert error.value.code == "VALIDATION_ERROR"
    with pytest.raises(RuleViolation) as error:
        settle(me, debt.id, 100, cash, on=date(2026, 12, 1))
    assert error.value.code == "FUTURE_DATE_NOT_ALLOWED"
    me.ref.archive_account(cash)
    with pytest.raises(RuleViolation) as error:
        settle(me, debt.id, 100, cash)
    assert error.value.code == "ACCOUNT_ARCHIVED"


# ---------------------------------------------------------------- TC-26 / R-20
def test_tc26_voiding_a_settlement_increases_the_remaining_amount(me: Actor) -> None:
    cash = me.account(opening=10_000)
    debt = new_debt(me, 1_000).debt
    first = settle(me, debt.id, 300, cash)
    settle(me, debt.id, 200, cash)
    assert me.balance(cash) == 9_500

    voided = me.debts.void_settlement(debt.id, first.settlement.id, reason="اشتباه")  # type: ignore[union-attr]
    assert voided.debt.remaining_rial == 800
    assert voided.debt.status == DebtStatus.PARTIAL
    assert voided.settlement is not None and voided.settlement.voided is True
    assert me.balance(cash) == 9_800
    assert_inv02(me)

    with pytest.raises(Conflict) as error:
        me.debts.void_settlement(debt.id, first.settlement.id)  # type: ignore[union-attr]
    assert error.value.code == "ALREADY_VOIDED"

    # the freed amount can be paid again
    assert settle(me, debt.id, 300, cash).debt.remaining_rial == 500


def test_voiding_the_only_settlement_reopens_the_debt(me: Actor) -> None:
    cash = me.account()
    debt = new_debt(me, 100, RECEIVABLE).debt
    paid = settle(me, debt.id, 100, cash)
    assert paid.debt.status == DebtStatus.SETTLED
    reopened = me.debts.void_settlement(debt.id, paid.settlement.id).debt  # type: ignore[union-attr]
    assert (reopened.status, reopened.remaining_rial) == (DebtStatus.OPEN, 100)
    assert me.balance(cash) == 0


def test_a_settlement_of_another_debt_cannot_be_voided_through_this_debt(me: Actor) -> None:
    cash = me.account()
    one, two = new_debt(me, 100).debt, new_debt(me, 100).debt
    paid = settle(me, one.id, 50, cash)
    with pytest.raises(NotFound):
        me.debts.void_settlement(two.id, paid.settlement.id)  # type: ignore[union-attr]


# ------------------------------------------------------------------------ cancel
def test_cancel_rules(me: Actor) -> None:
    cash = me.account()
    debt = new_debt(me, 100).debt
    settle(me, debt.id, 10, cash)
    with pytest.raises(RuleViolation) as error:
        me.debts.cancel_debt(debt.id)
    assert error.value.code == "DEBT_HAS_SETTLEMENTS"

    clean = new_debt(me, 100).debt
    assert me.debts.cancel_debt(clean.id).debt.status == DebtStatus.CANCELLED
    with pytest.raises(Conflict) as again:
        me.debts.cancel_debt(clean.id)
    assert again.value.code == "INVALID_STATE_TRANSITION"
    with pytest.raises(RuleViolation) as closed:
        settle(me, clean.id, 10, cash)
    assert closed.value.code == "DEBT_NOT_OPEN"


def test_cancelling_a_loan_reverses_its_principal(me: Actor) -> None:
    bank = me.account(opening=50)
    loan = new_debt(me, 1_000, origin=DebtOrigin.LOAN, principal_account_id=bank).debt
    assert me.balance(bank) == 1_050
    cancelled = me.debts.cancel_debt(loan.id)
    assert cancelled.debt.status == DebtStatus.CANCELLED
    assert me.balance(bank) == 50
    assert me.reports.cash_flow(D, D).net_rial == 0  # the voided principal is not counted


# --------------------------------------------------------------------- listing
def test_listing_and_filters(me: Actor) -> None:
    cash = me.account()
    party = me.party()
    late = new_debt(me, 100, PAYABLE, party=party, due_date=date(2026, 12, 1)).debt
    early = new_debt(me, 100, PAYABLE, due_date=date(2026, 11, 1)).debt
    undated = new_debt(me, 100, RECEIVABLE).debt
    settle(me, early.id, 100, cash)

    everything = me.debts.list_debts()
    assert [d.id for d in everything][:2] == [early.id, late.id]  # by due date, undated last
    assert everything[-1].id == undated.id
    assert [d.id for d in me.debts.list_debts(direction=RECEIVABLE)] == [undated.id]
    assert [d.id for d in me.debts.list_debts(status=DebtStatus.SETTLED)] == [early.id]
    assert [d.id for d in me.debts.list_debts(party_id=party)] == [late.id]
    assert [d.id for d in me.debts.list_debts(due_before=date(2026, 11, 15))] == [early.id]
    assert len(me.debts.list_settlements(early.id)) == 1


# ----------------------------------------------- recognised credit sale (R-15 input)
def test_recognised_credit_sale_counts_as_income_once(me: Actor) -> None:
    cash = me.account()
    sales = me.category(CategoryKind.INCOME, "فروش اعتباری")
    sale = new_debt(me, 800, RECEIVABLE, recognize_in_pnl=True, category_id=sales).debt
    assert me.reports.profit_and_loss(D, D).income_rial == 800
    settle(me, sale.id, 800, cash)  # collecting the money later is not income again
    assert me.reports.profit_and_loss(D, D).income_rial == 800
    assert me.reports.cash_flow(D, D).net_rial == 800
