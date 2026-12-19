"""Ledger rules: R-05 balance, R-06 income/expense, R-07 transfer, R-20 void/replace."""

import uuid
from datetime import date

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app.domain.enums import CategoryKind, TransactionKind, TransactionStatus
from app.domain.errors import Conflict, NotFound, RuleViolation
from app.models import AuditLog, LedgerEntry, Transaction
from app.services.schemas import (
    CreateTransaction,
    CreateTransfer,
    UpdateTransactionDetails,
)
from tests.services.actors import TODAY, TOMAN, Actor, D

pytestmark = pytest.mark.integration


# ------------------------------------------------------------------ TC-06 / R-05
def test_tc06_balance_is_opening_plus_ledger_entries(me: Actor) -> None:
    cash = me.account(opening=5_000_000 * TOMAN)
    me.income(3_000_000 * TOMAN, cash)
    me.expense(1_200_000 * TOMAN, cash)
    assert me.balance(cash) == 6_800_000 * TOMAN  # the example of R-05


def test_tc06_negative_balance_is_allowed_with_a_warning(me: Actor) -> None:
    cash = me.account(opening=1_000 * TOMAN)
    result = me.expense(5_000 * TOMAN, cash)
    assert result.negative_balance_warning is True
    assert me.balance(cash) == -4_000 * TOMAN
    assert me.income(100 * TOMAN, cash).negative_balance_warning is False


def test_tc06_transaction_can_be_stored_and_read_back(me: Actor) -> None:
    cash = me.account()
    category = me.category(CategoryKind.INCOME)
    created = me.ledger.create_transaction(
        CreateTransaction(
            kind=TransactionKind.INCOME,
            amount_rial=200_000_000,
            account_id=cash,
            category_id=category,
            occurred_on=D,
            description="فروش روزانه",
        )
    ).transaction
    fetched = me.ledger.get_transaction(created.id)
    assert fetched == created
    assert fetched.amount_rial == 200_000_000
    assert fetched.occurred_on_jalali == "1405/07/28"  # 2026-10-20
    assert [(e.account_id, e.amount_rial) for e in fetched.entries] == [(cash, 200_000_000)]
    page = me.ledger.list_transactions()
    assert [t.id for t in page.items] == [created.id] and page.total == 1


# ------------------------------------------------------------------ TC-01 / TC-05
@pytest.mark.parametrize("bad", [1.5, "100", True])
def test_tc01_schema_rejects_non_integer_amounts(me: Actor, bad: object) -> None:
    with pytest.raises(ValidationError):
        CreateTransaction(
            kind=TransactionKind.INCOME,
            amount_rial=bad,
            account_id=uuid.uuid4(),
            category_id=uuid.uuid4(),
            occurred_on=D,
        )


@pytest.mark.parametrize("amount", [0, -5, 10**13 + 1])
def test_tc05_amount_out_of_range_is_rejected_by_the_service(me: Actor, amount: int) -> None:
    cash = me.account()
    with pytest.raises(RuleViolation) as error:
        me.income(amount, cash)
    assert error.value.code == "AMOUNT_OUT_OF_RANGE"
    assert me.balance(cash) == 0


def test_tc05_future_dates_are_rejected_but_today_is_fine(me: Actor) -> None:
    cash = me.account()
    me.income(10, cash, on=TODAY)
    with pytest.raises(RuleViolation) as error:
        me.income(10, cash, on=date(2026, 10, 27))
    assert error.value.code == "FUTURE_DATE_NOT_ALLOWED"
    assert me.balance(cash) == 10


# ---------------------------------------------------------------- TC-07 / R-06
def test_tc07_income_adds_and_expense_subtracts(me: Actor) -> None:
    cash = me.account()
    income = me.income(700, cash).transaction
    expense = me.expense(200, cash).transaction
    assert income.entries[0].amount_rial == 700
    assert expense.entries[0].amount_rial == -200
    assert me.balance(cash) == 500


def test_tc07_category_kind_must_match(me: Actor) -> None:
    cash = me.account()
    wrong = me.category(CategoryKind.EXPENSE)
    with pytest.raises(RuleViolation) as error:
        me.income(100, cash, category=wrong)
    assert error.value.code == "CATEGORY_KIND_MISMATCH"


def test_archived_account_cannot_be_used(me: Actor) -> None:
    cash = me.account()
    me.ref.archive_account(cash)
    with pytest.raises(RuleViolation) as error:
        me.income(100, cash)
    assert error.value.code == "ACCOUNT_ARCHIVED"


# ------------------------------------------------------- TC-08 / R-07 / INV-01
def test_tc08_transfer_is_neither_income_nor_expense(me: Actor) -> None:
    cash = me.account(opening=5_000_000 * TOMAN)
    bank = me.account(opening=0)
    before_total = me.total_balance()
    result = me.ledger.create_transfer(
        CreateTransfer(
            from_account_id=cash, to_account_id=bank, amount_rial=2_000_000 * TOMAN, occurred_on=D
        )
    )
    assert me.balance(cash) == 3_000_000 * TOMAN
    assert me.balance(bank) == 2_000_000 * TOMAN
    assert me.total_balance() == before_total  # INV-01
    assert sorted(e.amount_rial for e in result.transaction.entries) == [
        -2_000_000 * TOMAN,
        2_000_000 * TOMAN,
    ]
    pnl = me.reports.profit_and_loss(D, D)
    assert (pnl.income_rial, pnl.expense_rial, pnl.profit_rial) == (0, 0, 0)
    flow = me.reports.cash_flow(D, D)
    assert (flow.inflow_rial, flow.outflow_rial) == (0, 0)


def test_tc08_transfer_between_the_same_account_is_rejected(me: Actor) -> None:
    cash = me.account()
    with pytest.raises(RuleViolation) as error:
        me.ledger.create_transfer(
            CreateTransfer(from_account_id=cash, to_account_id=cash, amount_rial=5, occurred_on=D)
        )
    assert error.value.code == "SAME_ACCOUNT_TRANSFER"


# ---------------------------------------------------------------- TC-25 / R-20
def test_tc25_voiding_restores_balance_and_leaves_a_trail(me: Actor) -> None:
    cash = me.account(opening=100)
    original = me.income(5_000 * TOMAN, cash).transaction
    result = me.ledger.void_transaction(original.id, reason="اشتباه ثبت شد")

    assert me.balance(cash) == 100
    assert result.transaction.status == TransactionStatus.VOIDED
    assert result.reversal is not None
    assert result.reversal.kind == TransactionKind.REVERSAL
    assert result.reversal.reverses_transaction_id == original.id
    assert result.reversal.occurred_on == original.occurred_on  # a void erases history
    assert [e.amount_rial for e in result.reversal.entries] == [-5_000 * TOMAN]

    pnl = me.reports.profit_and_loss(D, D)
    assert pnl.income_rial == 0  # neither the original nor the reversal is counted
    assert me.reports.cash_flow(D, D).net_rial == 0
    assert me.ledger.list_transactions().total == 0
    assert me.ledger.list_transactions(include_voided=True).total == 2

    actions = (
        me.session.execute(
            select(AuditLog.action).where(
                AuditLog.user_id == me.user_id, AuditLog.entity_id == original.id
            )
        )
        .scalars()
        .all()
    )
    assert "transaction.void" in actions and "transaction.income.create" in actions


def test_tc25_a_transaction_can_only_be_voided_once(me: Actor) -> None:
    cash = me.account()
    original = me.income(10, cash).transaction
    me.ledger.void_transaction(original.id)
    with pytest.raises(Conflict) as error:
        me.ledger.void_transaction(original.id)
    assert error.value.code == "ALREADY_VOIDED"
    assert me.balance(cash) == 0


def test_tc25_a_reversal_cannot_be_voided(me: Actor) -> None:
    cash = me.account()
    reversal = me.ledger.void_transaction(me.income(10, cash).transaction.id).reversal
    assert reversal is not None
    with pytest.raises(RuleViolation) as error:
        me.ledger.void_transaction(reversal.id)
    assert error.value.code == "CANNOT_VOID_DIRECTLY"


def test_tc25_void_of_unknown_transaction_is_not_found(me: Actor) -> None:
    with pytest.raises(NotFound):
        me.ledger.void_transaction(uuid.uuid4())


def test_void_of_a_transfer_restores_both_accounts(me: Actor) -> None:
    a, b = me.account(opening=1_000), me.account()
    transfer = me.ledger.create_transfer(
        CreateTransfer(from_account_id=a, to_account_id=b, amount_rial=400, occurred_on=D)
    ).transaction
    me.ledger.void_transaction(transfer.id)
    assert (me.balance(a), me.balance(b)) == (1_000, 0)


# ---------------------------------------------------------------- TC-26 (edit)
def test_tc26_replace_voids_the_original_and_posts_the_new_version_atomically(me: Actor) -> None:
    cash, bank = me.account(), me.account()
    category = me.category(CategoryKind.EXPENSE)
    original = me.expense(1_000, cash, category=category).transaction
    result = me.ledger.replace_transaction(
        original.id,
        CreateTransaction(
            kind=TransactionKind.EXPENSE,
            amount_rial=1_500,
            account_id=bank,
            category_id=category,
            occurred_on=D,
        ),
    )
    assert (me.balance(cash), me.balance(bank)) == (0, -1_500)
    assert result.transaction.amount_rial == 1_500
    assert result.reversal is not None and result.reversal.reverses_transaction_id == original.id
    assert me.reports.profit_and_loss(D, D).expense_rial == 1_500


def test_tc26_failed_replacement_changes_nothing(me: Actor) -> None:
    cash = me.account()
    original = me.income(1_000, cash).transaction
    with pytest.raises(RuleViolation):
        me.ledger.replace_transaction(
            original.id,
            CreateTransaction(
                kind=TransactionKind.INCOME,
                amount_rial=0,  # invalid
                account_id=cash,
                category_id=me.category(CategoryKind.INCOME),
                occurred_on=D,
            ),
        )
    assert me.balance(cash) == 1_000
    assert me.ledger.get_transaction(original.id).status == TransactionStatus.POSTED


def test_replace_must_keep_the_same_kind(me: Actor) -> None:
    cash = me.account()
    original = me.income(10, cash).transaction
    with pytest.raises(RuleViolation):
        me.ledger.replace_transaction(
            original.id,
            CreateTransaction(
                kind=TransactionKind.EXPENSE,
                amount_rial=10,
                account_id=cash,
                category_id=me.category(CategoryKind.EXPENSE),
                occurred_on=D,
            ),
        )


def test_details_can_be_edited_without_touching_money(me: Actor) -> None:
    cash = me.account()
    original = me.income(100, cash).transaction
    new_category = me.category(CategoryKind.INCOME, "جدید")
    updated = me.ledger.update_details(
        original.id, UpdateTransactionDetails(description="توضیح", category_id=new_category)
    ).transaction
    assert (updated.description, updated.category_id) == ("توضیح", new_category)
    assert me.balance(cash) == 100
    assert (
        me.session.execute(
            select(func.count()).select_from(LedgerEntry).where(LedgerEntry.user_id == me.user_id)
        ).scalar_one()
        == 1
    )
    wrong_kind = me.category(CategoryKind.EXPENSE)
    with pytest.raises(RuleViolation):
        me.ledger.update_details(original.id, UpdateTransactionDetails(category_id=wrong_kind))


def test_list_filters(me: Actor) -> None:
    a, b = me.account(), me.account()
    me.income(10, a, on=date(2026, 10, 1))
    me.expense(5, b, on=date(2026, 10, 15))
    assert me.ledger.list_transactions(account_id=a).total == 1
    assert me.ledger.list_transactions(kind=TransactionKind.EXPENSE).total == 1
    assert me.ledger.list_transactions(date_from=date(2026, 10, 10)).total == 1
    assert me.ledger.list_transactions(date_to=date(2026, 10, 10)).total == 1
    page = me.ledger.list_transactions(page_size=1, page=2)
    assert (len(page.items), page.total) == (1, 2)
    count = me.session.execute(
        select(func.count()).select_from(Transaction).where(Transaction.user_id == me.user_id)
    ).scalar_one()
    assert count == 2
