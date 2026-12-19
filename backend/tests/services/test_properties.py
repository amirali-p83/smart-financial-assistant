"""Property-based tests on the real database (TC-02, INV-01, INV-02, INV-04).

Hypothesis generates random sequences of operations. After each sequence the database must agree
with a tiny independent model, and the structural invariants must hold.
"""

import uuid
from collections.abc import Callable
from datetime import date
from typing import Any

import pytest
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from app.domain.enums import CategoryKind, DebtDirection, DebtStatus
from app.domain.errors import RuleViolation
from app.services.schemas import CreateDebt, CreateTransfer, SettleDebt
from tests.services.actors import Actor, D
from tests.services.test_debts import assert_inv02

pytestmark = pytest.mark.integration

SETTINGS = settings(
    max_examples=25,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)

amount = st.integers(min_value=1, max_value=10**9)
index = st.integers(min_value=0, max_value=2)
operation = st.one_of(
    st.tuples(st.just("income"), index, amount),
    st.tuples(st.just("expense"), index, amount),
    st.tuples(st.just("transfer"), index, index, amount),
)


def apply_operations(
    me: Actor, accounts: list[uuid.UUID], model: list[int], ops: list[tuple[Any, ...]]
) -> tuple[int, int]:
    income_cat = me.category(CategoryKind.INCOME)
    expense_cat = me.category(CategoryKind.EXPENSE)
    incomes = expenses = 0
    for op in ops:
        if op[0] == "income":
            me.income(op[2], accounts[op[1]], category=income_cat)
            model[op[1]] += op[2]
            incomes += op[2]
        elif op[0] == "expense":
            me.expense(op[2], accounts[op[1]], category=expense_cat)
            model[op[1]] -= op[2]
            expenses += op[2]
        else:
            _, src, dst, value = op
            assume(src != dst)
            me.ledger.create_transfer(
                CreateTransfer(
                    from_account_id=accounts[src],
                    to_account_id=accounts[dst],
                    amount_rial=value,
                    occurred_on=D,
                )
            )
            model[src] -= value
            model[dst] += value
    return incomes, expenses


# INV-01 / TC-02: transfers never change the total; balances match an independent model
@SETTINGS
@given(
    openings=st.lists(st.integers(0, 10**9), min_size=3, max_size=3),
    ops=st.lists(operation, max_size=12),
)
def test_inv01_total_balance_only_changes_by_income_and_expense(
    make_actor: Callable[[], Actor], openings: list[int], ops: list[tuple[Any, ...]]
) -> None:
    me = make_actor()
    accounts = [me.account(opening=o) for o in openings]
    model = list(openings)
    incomes, expenses = apply_operations(me, accounts, model, ops)

    actual = [me.balance(a) for a in accounts]
    assert actual == model
    assert sum(actual) == sum(openings) + incomes - expenses
    pnl = me.reports.profit_and_loss(D, D)
    assert (pnl.income_rial, pnl.expense_rial) == (incomes, expenses)
    assert me.reports.cash_flow(D, D).net_rial == incomes - expenses


# INV-04: voiding everything returns the books to their starting point
@SETTINGS
@given(
    openings=st.lists(st.integers(0, 10**9), min_size=3, max_size=3),
    ops=st.lists(operation, min_size=1, max_size=10),
)
def test_inv04_an_operation_and_its_reversal_cancel_out(
    make_actor: Callable[[], Actor], openings: list[int], ops: list[tuple[Any, ...]]
) -> None:
    me = make_actor()
    accounts = [me.account(opening=o) for o in openings]
    apply_operations(me, accounts, list(openings), ops)

    for tx in me.ledger.list_transactions(page_size=100).items:
        me.ledger.void_transaction(tx.id)

    assert [me.balance(a) for a in accounts] == openings
    assert me.ledger.list_transactions().total == 0
    pnl = me.reports.profit_and_loss(D, D)
    assert (pnl.income_rial, pnl.expense_rial) == (0, 0)
    assert me.reports.cash_flow(D, D).net_rial == 0


debt_action = st.one_of(
    st.tuples(st.just("settle"), st.integers(1, 1500)),
    st.tuples(st.just("void"), st.integers(0, 20)),
)


# INV-02 / TC-11 / TC-26: random settle/void sequences keep the debt consistent
@SETTINGS
@given(
    original=st.integers(1, 1000),
    direction=st.sampled_from(list(DebtDirection)),
    actions=st.lists(debt_action, max_size=14),
)
def test_inv02_settlements_always_add_up_to_the_settled_amount(
    make_actor: Callable[[], Actor],
    original: int,
    direction: DebtDirection,
    actions: list[tuple[str, int]],
) -> None:
    me = make_actor()
    cash = me.account(opening=10**6)
    debt = me.debts.create_debt(
        CreateDebt(party_id=me.party(), direction=direction, amount_rial=original, issued_on=D)
    ).debt
    sign = -1 if direction == DebtDirection.PAYABLE else 1
    settlements: list[tuple[uuid.UUID, int, bool]] = []  # (id, amount, voided)

    for kind, value in actions:
        valid = [i for i, s in enumerate(settlements) if not s[2]]
        remaining = original - sum(settlements[i][1] for i in valid)
        if kind == "settle":
            if value > remaining:
                with pytest.raises(RuleViolation) as error:
                    me.debts.settle_debt(
                        debt.id, SettleDebt(amount_rial=value, account_id=cash, paid_on=D)
                    )
                assert error.value.code == "OVERPAYMENT"
            else:
                done = me.debts.settle_debt(
                    debt.id, SettleDebt(amount_rial=value, account_id=cash, paid_on=D)
                )
                assert done.settlement is not None
                settlements.append((done.settlement.id, value, False))
        elif valid:
            pick = valid[value % len(valid)]
            sid, sval, _ = settlements[pick]
            me.debts.void_settlement(debt.id, sid)
            settlements[pick] = (sid, sval, True)

        settled = sum(s[1] for s in settlements if not s[2])
        current = me.debts.get_debt(debt.id)
        assert current.settled_amount_rial == settled
        assert current.remaining_rial == original - settled >= 0
        expected = (
            DebtStatus.OPEN
            if settled == 0
            else DebtStatus.SETTLED
            if settled == original
            else DebtStatus.PARTIAL
        )
        assert current.status == expected
        assert me.balance(cash) == 10**6 + sign * settled

    assert_inv02(me)


@given(st.dates(min_value=date(2020, 1, 1), max_value=date(2026, 10, 26)))
def test_dates_up_to_today_are_always_accepted(d: date) -> None:
    from app.domain.jalali import format_jalali, parse_jalali

    assert parse_jalali(format_jalali(d)) == d
