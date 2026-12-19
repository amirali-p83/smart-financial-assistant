"""Cheques: R-12 lifecycle, R-13 meaning of clearing."""

import uuid
from datetime import date
from typing import Any

import pytest

from app.domain.enums import (
    CategoryKind,
    ChequeDirection,
    ChequeStatus,
    DebtDirection,
    DebtStatus,
    TransactionKind,
)
from app.domain.errors import Conflict, RuleViolation
from app.services.schemas import (
    ChequeResult,
    ClearCheque,
    CreateCheque,
    CreateDebt,
    DebtResult,
    SettleDebt,
)
from tests.services.actors import TODAY, TOMAN, Actor, D

pytestmark = pytest.mark.integration

ISSUED, RECEIVED = ChequeDirection.ISSUED, ChequeDirection.RECEIVED
PAYABLE_DIR, RECEIVABLE_DIR = DebtDirection.PAYABLE, DebtDirection.RECEIVABLE
DUE = date(2026, 12, 16)  # 25 Azar 1405


def new_cheque(
    me: Actor,
    amount: int,
    direction: ChequeDirection = ISSUED,
    *,
    party: uuid.UUID | None = None,
    number: str | None = None,
    **extra: object,
) -> ChequeResult:
    fields: dict[str, object] = {
        "direction": direction,
        "party_id": party or me.party(),
        "cheque_number": number or uuid.uuid4().hex[:10],
        "bank_name": "ملی",
        "amount_rial": amount,
        "due_date": DUE,
        **extra,
    }
    return me.cheques.create_cheque(CreateCheque(**fields))


def new_debt(me: Actor, amount: int, direction: DebtDirection, party: uuid.UUID) -> DebtResult:
    return me.debts.create_debt(
        CreateDebt(party_id=party, direction=direction, amount_rial=amount, issued_on=D)
    )


def clear(
    me: Actor, cheque_id: uuid.UUID, account: uuid.UUID | None, **extra: object
) -> ChequeResult:
    return me.cheques.clear_cheque(
        cheque_id,
        ClearCheque(cleared_on=D, account_id=account, **extra),
    )


# --------------------------------------------------------------- TC-14 / R-12 table
def test_tc14_valid_transitions_from_pending(me: Actor) -> None:
    bank = me.account()
    cat = me.category(CategoryKind.EXPENSE)
    assert (
        me.cheques.bounce_cheque(new_cheque(me, 10).cheque.id).cheque.status == ChequeStatus.BOUNCED
    )
    assert (
        me.cheques.cancel_cheque(new_cheque(me, 10).cheque.id).cheque.status
        == ChequeStatus.CANCELLED
    )
    cleared = clear(me, new_cheque(me, 10, category_id=cat).cheque.id, bank)
    assert cleared.cheque.status == ChequeStatus.CLEARED


@pytest.mark.parametrize("terminal", ["bounced", "cancelled", "cleared"])
@pytest.mark.parametrize("action", ["clear", "bounce", "cancel", "revert"])
def test_tc14_every_other_transition_is_rejected(me: Actor, terminal: str, action: str) -> None:
    bank = me.account()
    cat = me.category(CategoryKind.EXPENSE)
    cheque = new_cheque(me, 10, category_id=cat).cheque
    if terminal == "bounced":
        me.cheques.bounce_cheque(cheque.id)
    elif terminal == "cancelled":
        me.cheques.cancel_cheque(cheque.id)
    else:
        clear(me, cheque.id, bank)

    if terminal == "cleared" and action == "revert":
        return  # the one allowed transition out of cleared (tested below)
    operations = {
        "clear": lambda: clear(me, cheque.id, bank),
        "bounce": lambda: me.cheques.bounce_cheque(cheque.id),
        "cancel": lambda: me.cheques.cancel_cheque(cheque.id),
        "revert": lambda: me.cheques.revert_clearing(cheque.id),
    }
    with pytest.raises(Conflict) as error:
        operations[action]()
    assert error.value.code == "INVALID_STATE_TRANSITION"


def test_tc14_a_pending_cheque_cannot_be_reverted(me: Actor) -> None:
    with pytest.raises(Conflict) as error:
        me.cheques.revert_clearing(new_cheque(me, 10).cheque.id)
    assert error.value.code == "INVALID_STATE_TRANSITION"


# ---------------------------------------------------------------- TC-15 / R-12
def test_tc15_pending_cheque_does_not_change_the_balance_until_cleared(me: Actor) -> None:
    bank = me.account(opening=1_000 * TOMAN)
    cat = me.category(CategoryKind.INCOME)
    cheque = new_cheque(me, 20_000_000 * TOMAN, RECEIVED, category_id=cat).cheque
    assert me.balance(bank) == 1_000 * TOMAN
    cleared = clear(me, cheque.id, bank)
    assert me.balance(bank) == 1_000 * TOMAN + 20_000_000 * TOMAN
    assert cleared.cheque.clearing_transaction_id == cleared.transaction.id  # type: ignore[union-attr]
    assert cleared.cheque.cleared_on == D


def test_tc15_bounced_cheque_changes_nothing(me: Actor) -> None:
    bank = me.account(opening=500)
    cheque = new_cheque(me, 300, RECEIVED).cheque
    me.cheques.bounce_cheque(cheque.id)
    assert me.balance(bank) == 500
    assert me.reports.cash_flow(D, TODAY).net_rial == 0


# ---------------------------------------------------------------- TC-16 / R-13
def test_tc16_received_cheque_linked_to_a_receivable_settles_it(me: Actor) -> None:
    bank = me.account()
    customer = me.party()
    debt = new_debt(me, 20_000_000 * TOMAN, RECEIVABLE_DIR, customer).debt
    cheque = new_cheque(me, 20_000_000 * TOMAN, RECEIVED, party=customer, debt_id=debt.id).cheque
    assert me.debts.get_debt(debt.id).remaining_rial == 20_000_000 * TOMAN  # pending: no effect

    result = clear(me, cheque.id, bank)
    assert result.debt is not None and result.debt.status == DebtStatus.SETTLED
    assert me.balance(bank) == 20_000_000 * TOMAN
    assert result.transaction is not None
    assert result.transaction.kind == TransactionKind.CHEQUE_CLEARING
    assert me.reports.profit_and_loss(D, D).income_rial == 0  # a settlement is not income


def test_tc16_issued_cheque_pays_part_of_a_payable(me: Actor) -> None:
    bank = me.account(opening=100_000_000 * TOMAN)
    supplier = me.party()
    debt = new_debt(me, 30_000_000 * TOMAN, PAYABLE_DIR, supplier).debt
    cheque = new_cheque(me, 12_000_000 * TOMAN, ISSUED, party=supplier, debt_id=debt.id).cheque
    result = clear(me, cheque.id, bank)
    assert result.debt is not None
    assert (result.debt.remaining_rial, result.debt.status) == (
        18_000_000 * TOMAN,
        DebtStatus.PARTIAL,
    )
    assert me.balance(bank) == 88_000_000 * TOMAN
    assert me.reports.profit_and_loss(D, D).expense_rial == 0


def test_tc16_a_bounced_cheque_leaves_the_debt_open(me: Actor) -> None:
    supplier = me.party()
    debt = new_debt(me, 1_000, PAYABLE_DIR, supplier).debt
    cheque = new_cheque(me, 1_000, ISSUED, party=supplier, debt_id=debt.id).cheque
    me.cheques.bounce_cheque(cheque.id)
    assert me.debts.get_debt(debt.id).status == DebtStatus.OPEN
    assert me.debts.get_debt(debt.id).remaining_rial == 1_000


def test_tc16_clearing_more_than_the_remaining_debt_fails_atomically(me: Actor) -> None:
    bank = me.account(opening=10_000)
    supplier = me.party()
    debt = new_debt(me, 1_000, PAYABLE_DIR, supplier).debt
    cheque = new_cheque(me, 900, ISSUED, party=supplier, debt_id=debt.id).cheque
    me.debts.settle_debt(  # someone pays most of it by cash first
        debt.id, SettleDebt(amount_rial=500, account_id=bank, paid_on=D)
    )
    with pytest.raises(RuleViolation) as error:
        clear(me, cheque.id, bank)
    assert error.value.code == "OVERPAYMENT"
    assert me.cheques.get_cheque(cheque.id).status == ChequeStatus.PENDING
    assert me.balance(bank) == 9_500
    assert me.debts.get_debt(debt.id).remaining_rial == 500


# ---------------------------------------------------------------- TC-17 / R-13
def test_tc17_cheque_linked_to_a_category_records_income_or_expense(me: Actor) -> None:
    bank = me.account(opening=1_000)
    rent = me.category(CategoryKind.EXPENSE, "اجاره")
    sales = me.category(CategoryKind.INCOME, "فروش")
    paid = clear(me, new_cheque(me, 400, ISSUED, category_id=rent).cheque.id, bank)
    got = clear(me, new_cheque(me, 900, RECEIVED, category_id=sales).cheque.id, bank)
    assert paid.transaction is not None and paid.transaction.kind == TransactionKind.EXPENSE
    assert got.transaction is not None and got.transaction.kind == TransactionKind.INCOME
    assert me.balance(bank) == 1_500
    pnl = me.reports.profit_and_loss(D, D)
    assert (pnl.income_rial, pnl.expense_rial) == (900, 400)


def test_tc17_a_cheque_with_no_purpose_needs_a_category_at_clearing(me: Actor) -> None:
    bank = me.account()
    cheque = new_cheque(me, 100, RECEIVED).cheque
    with pytest.raises(RuleViolation) as error:
        clear(me, cheque.id, bank)
    assert error.value.code == "CATEGORY_REQUIRED"
    assert me.cheques.get_cheque(cheque.id).status == ChequeStatus.PENDING

    wrong_kind = me.category(CategoryKind.EXPENSE)
    with pytest.raises(RuleViolation) as mismatch:
        clear(me, cheque.id, bank, category_id=wrong_kind)
    assert mismatch.value.code == "CATEGORY_KIND_MISMATCH"

    sales = me.category(CategoryKind.INCOME)
    done = clear(me, cheque.id, bank, category_id=sales)
    assert done.cheque.category_id == sales
    assert me.balance(bank) == 100


def test_account_can_be_given_at_creation_or_at_clearing(me: Actor) -> None:
    bank = me.account()
    cat = me.category(CategoryKind.INCOME)
    pre = new_cheque(me, 10, RECEIVED, category_id=cat, account_id=bank).cheque
    assert clear(me, pre.id, None).cheque.account_id == bank
    no_account = new_cheque(me, 10, RECEIVED, category_id=cat).cheque
    with pytest.raises(RuleViolation) as error:
        clear(me, no_account.id, None)
    assert error.value.code == "ACCOUNT_REQUIRED"


# ----------------------------------------------------------------- revert clearing
def test_revert_clearing_of_a_debt_cheque_restores_debt_and_balance(me: Actor) -> None:
    bank = me.account(opening=1_000)
    supplier = me.party()
    debt = new_debt(me, 600, PAYABLE_DIR, supplier).debt
    cheque = new_cheque(me, 600, ISSUED, party=supplier, debt_id=debt.id).cheque
    clear(me, cheque.id, bank)
    assert me.balance(bank) == 400

    reverted = me.cheques.revert_clearing(cheque.id, reason="چک برگشت خورد")
    assert reverted.cheque.status == ChequeStatus.PENDING
    assert reverted.cheque.clearing_transaction_id is None and reverted.cheque.cleared_on is None
    assert reverted.debt is not None and reverted.debt.remaining_rial == 600
    assert me.balance(bank) == 1_000

    again = clear(me, cheque.id, bank)  # can be cleared again after the revert
    assert again.cheque.status == ChequeStatus.CLEARED and me.balance(bank) == 400


def test_revert_clearing_of_a_category_cheque_removes_it_from_reports(me: Actor) -> None:
    bank = me.account()
    cat = me.category(CategoryKind.INCOME)
    cheque = new_cheque(me, 700, RECEIVED, category_id=cat).cheque
    clear(me, cheque.id, bank)
    me.cheques.revert_clearing(cheque.id)
    assert me.balance(bank) == 0
    assert me.reports.profit_and_loss(D, D).income_rial == 0


def test_clearing_transactions_cannot_be_voided_behind_the_cheques_back(me: Actor) -> None:
    bank = me.account()
    supplier = me.party()
    debt = new_debt(me, 100, PAYABLE_DIR, supplier).debt
    by_debt = clear(
        me, new_cheque(me, 100, ISSUED, party=supplier, debt_id=debt.id).cheque.id, bank
    )
    by_category = clear(
        me,
        new_cheque(me, 50, ISSUED, category_id=me.category(CategoryKind.EXPENSE)).cheque.id,
        bank,
    )
    for result in (by_debt, by_category):
        assert result.transaction is not None
        with pytest.raises(RuleViolation) as error:
            me.ledger.void_transaction(result.transaction.id)
        assert error.value.code == "CANNOT_VOID_DIRECTLY"
    settlement = me.debts.list_settlements(debt.id)[0]
    with pytest.raises(RuleViolation) as error:
        me.debts.void_settlement(debt.id, settlement.id)
    assert error.value.code == "CANNOT_VOID_DIRECTLY"


# --------------------------------------------------------------------- validations
def test_creation_rules(me: Actor) -> None:
    supplier, other = me.party(), me.party()
    payable = new_debt(me, 100, PAYABLE_DIR, supplier).debt
    expense_cat = me.category(CategoryKind.EXPENSE)
    income_cat = me.category(CategoryKind.INCOME)

    def expect(
        code: str, amount: int = 10, direction: ChequeDirection = ISSUED, **extra: Any
    ) -> None:
        with pytest.raises(RuleViolation) as error:
            new_cheque(me, amount, direction, **extra)
        assert error.value.code == code

    expect("CHEQUE_PURPOSE_CONFLICT", debt_id=payable.id, category_id=expense_cat, party=supplier)
    expect("CHEQUE_DEBT_MISMATCH", debt_id=payable.id, party=other)  # different party
    expect("CHEQUE_DEBT_MISMATCH", debt_id=payable.id, party=supplier, direction=RECEIVED)
    expect("CATEGORY_KIND_MISMATCH", category_id=income_cat)  # issued → expense category
    expect("AMOUNT_OUT_OF_RANGE", amount=0)
    expect("VALIDATION_ERROR", number="   ")


def test_a_closed_debt_cannot_get_new_cheques(me: Actor) -> None:
    supplier = me.party()
    debt = new_debt(me, 100, PAYABLE_DIR, supplier).debt
    me.debts.cancel_debt(debt.id)
    with pytest.raises(RuleViolation) as error:
        new_cheque(me, 10, ISSUED, party=supplier, debt_id=debt.id)
    assert error.value.code == "DEBT_NOT_OPEN"


def test_duplicate_cheque_numbers_are_rejected_per_bank_and_direction(me: Actor) -> None:
    party = me.party()
    new_cheque(me, 10, ISSUED, party=party, number="123456")
    with pytest.raises(Conflict) as error:
        new_cheque(me, 20, ISSUED, party=party, number="123456")
    assert error.value.code == "DUPLICATE_CHEQUE"
    new_cheque(me, 10, RECEIVED, party=party, number="123456")  # other direction: allowed
    new_cheque(me, 10, ISSUED, party=party, number="123456", bank_name="ملت")  # other bank


def test_a_debt_with_a_pending_cheque_cannot_be_cancelled(me: Actor) -> None:
    supplier = me.party()
    debt = new_debt(me, 100, PAYABLE_DIR, supplier).debt
    cheque = new_cheque(me, 100, ISSUED, party=supplier, debt_id=debt.id).cheque
    with pytest.raises(RuleViolation) as error:
        me.debts.cancel_debt(debt.id)
    assert error.value.code == "DEBT_HAS_PENDING_CHEQUES"
    me.cheques.cancel_cheque(cheque.id)
    assert me.debts.cancel_debt(debt.id).debt.status == DebtStatus.CANCELLED


def test_clearing_date_cannot_be_in_the_future(me: Actor) -> None:
    bank = me.account()
    cheque = new_cheque(me, 10, RECEIVED, category_id=me.category(CategoryKind.INCOME)).cheque
    with pytest.raises(RuleViolation) as error:
        me.cheques.clear_cheque(
            cheque.id, ClearCheque(cleared_on=date(2026, 12, 1), account_id=bank)
        )
    assert error.value.code == "FUTURE_DATE_NOT_ALLOWED"


def test_listing_filters(me: Actor) -> None:
    a = new_cheque(me, 10, ISSUED, due_date=date(2026, 11, 1)).cheque
    b = new_cheque(me, 10, RECEIVED, due_date=date(2026, 12, 1)).cheque
    me.cheques.bounce_cheque(b.id)
    assert [c.id for c in me.cheques.list_cheques()] == [a.id, b.id]
    assert [c.id for c in me.cheques.list_cheques(direction=ISSUED)] == [a.id]
    assert [c.id for c in me.cheques.list_cheques(status=ChequeStatus.BOUNCED)] == [b.id]
    assert [c.id for c in me.cheques.list_cheques(due_before=date(2026, 11, 15))] == [a.id]
