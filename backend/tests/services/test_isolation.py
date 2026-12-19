"""INV-05 at the service level: no user can see, change or reference another user's data."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

import pytest

from app.domain.enums import CategoryKind, ChequeDirection, DebtDirection
from app.domain.errors import NotFound
from app.services.schemas import (
    ClearCheque,
    CreateCheque,
    CreateDebt,
    CreateTransaction,
    CreateTransfer,
    SettleDebt,
)
from tests.services.actors import Actor, D

pytestmark = pytest.mark.integration


@dataclass
class Fixture:
    account: UUID
    account2: UUID
    category: UUID
    party: UUID
    tx: UUID
    debt: UUID
    settlement: UUID
    cheque: UUID
    cleared_cheque: UUID


@pytest.fixture
def alice_data(me: Actor) -> Fixture:
    account, account2 = me.account(opening=10_000), me.account()
    category = me.category(CategoryKind.INCOME)
    party = me.party()
    tx = me.income(100, account, category=category).transaction.id
    paid = me.debts.create_debt(
        CreateDebt(party_id=party, direction=DebtDirection.PAYABLE, amount_rial=500, issued_on=D)
    ).debt
    settlement = me.debts.settle_debt(
        paid.id, SettleDebt(amount_rial=100, account_id=account, paid_on=D)
    ).settlement
    assert settlement is not None
    open_debt = me.debts.create_debt(
        CreateDebt(party_id=party, direction=DebtDirection.PAYABLE, amount_rial=800, issued_on=D)
    ).debt
    cheque = me.cheques.create_cheque(
        CreateCheque(
            direction=ChequeDirection.ISSUED,
            party_id=party,
            cheque_number="1",
            bank_name="ملی",
            amount_rial=300,
            due_date=date(2026, 12, 1),
            debt_id=open_debt.id,
        )
    ).cheque.id
    done = me.cheques.create_cheque(
        CreateCheque(
            direction=ChequeDirection.RECEIVED,
            party_id=party,
            cheque_number="2",
            bank_name="ملی",
            amount_rial=50,
            due_date=D,
            category_id=category,
        )
    ).cheque.id
    me.cheques.clear_cheque(done, ClearCheque(cleared_on=D, account_id=account))
    return Fixture(account, account2, category, party, tx, paid.id, settlement.id, cheque, done)


def attempts(bob: Actor, a: Fixture) -> dict[str, Callable[[], object]]:
    """Every operation that takes an id, called by Bob with Alice's ids."""
    mine = bob.account()
    return {
        "get_account": lambda: bob.ref.get_account(a.account),
        "archive_account": lambda: bob.ref.archive_account(a.account),
        "get_party": lambda: bob.ref.get_party(a.party),
        "get_transaction": lambda: bob.ledger.get_transaction(a.tx),
        "void_transaction": lambda: bob.ledger.void_transaction(a.tx),
        "get_debt": lambda: bob.debts.get_debt(a.debt),
        "list_settlements": lambda: bob.debts.list_settlements(a.debt),
        "settle_debt": lambda: bob.debts.settle_debt(
            a.debt, SettleDebt(amount_rial=1, account_id=mine, paid_on=D)
        ),
        "void_settlement": lambda: bob.debts.void_settlement(a.debt, a.settlement),
        "cancel_debt": lambda: bob.debts.cancel_debt(a.debt),
        "get_cheque": lambda: bob.cheques.get_cheque(a.cheque),
        "clear_cheque": lambda: bob.cheques.clear_cheque(
            a.cheque, ClearCheque(cleared_on=D, account_id=mine)
        ),
        "bounce_cheque": lambda: bob.cheques.bounce_cheque(a.cheque),
        "cancel_cheque": lambda: bob.cheques.cancel_cheque(a.cheque),
        "revert_clearing": lambda: bob.cheques.revert_clearing(a.cleared_cheque),
        "income_into_alices_account": lambda: bob.ledger.create_transaction(
            CreateTransaction(
                kind="income",
                amount_rial=1,
                account_id=a.account,
                category_id=bob.category(CategoryKind.INCOME),
                occurred_on=D,
            )
        ),
        "income_with_alices_category": lambda: bob.ledger.create_transaction(
            CreateTransaction(
                kind="income",
                amount_rial=1,
                account_id=mine,
                category_id=a.category,
                occurred_on=D,
            )
        ),
        "transfer_to_alices_account": lambda: bob.ledger.create_transfer(
            CreateTransfer(
                from_account_id=mine, to_account_id=a.account, amount_rial=1, occurred_on=D
            )
        ),
        "debt_with_alices_party": lambda: bob.debts.create_debt(
            CreateDebt(
                party_id=a.party, direction=DebtDirection.PAYABLE, amount_rial=1, issued_on=D
            )
        ),
        "cheque_with_alices_party": lambda: bob.cheques.create_cheque(
            CreateCheque(
                direction=ChequeDirection.ISSUED,
                party_id=a.party,
                cheque_number="9",
                bank_name="ملی",
                amount_rial=1,
                due_date=D,
            )
        ),
    }


def test_inv05_every_operation_answers_not_found_for_another_users_ids(
    me: Actor, make_actor: Callable[[], Actor], alice_data: Fixture
) -> None:
    bob = make_actor()
    for name, call in attempts(bob, alice_data).items():
        with pytest.raises(NotFound) as error:
            call()
        assert error.value.code == "NOT_FOUND", name


def test_inv05_the_answer_is_identical_for_foreign_and_nonexistent_ids(
    make_actor: Callable[[], Actor], alice_data: Fixture
) -> None:
    bob = make_actor()
    with pytest.raises(NotFound) as foreign:
        bob.debts.get_debt(alice_data.debt)
    with pytest.raises(NotFound) as missing:
        bob.debts.get_debt(uuid4())
    assert (foreign.value.code, foreign.value.message) == (
        missing.value.code,
        missing.value.message,
    )


def test_inv05_nothing_of_alice_changed_after_bobs_attempts(
    me: Actor, make_actor: Callable[[], Actor], alice_data: Fixture
) -> None:
    before = (me.balance(alice_data.account), me.debts.get_debt(alice_data.debt))
    bob = make_actor()
    for call in attempts(bob, alice_data).values():
        with pytest.raises(NotFound):
            call()
    assert (me.balance(alice_data.account), me.debts.get_debt(alice_data.debt)) == before


def test_inv05_lists_and_reports_only_contain_own_data(
    me: Actor, make_actor: Callable[[], Actor], alice_data: Fixture
) -> None:
    bob = make_actor()
    assert bob.ref.list_accounts() == [] and bob.ref.list_parties() == []
    assert bob.ref.list_categories() == []
    assert bob.ledger.list_transactions().total == 0
    assert bob.debts.list_debts() == [] and bob.cheques.list_cheques() == []
    assert bob.reports.total_balance() == 0
    assert bob.reports.profit_and_loss(D, D).income_rial == 0
    assert bob.reports.cash_flow(D, D).net_rial == 0
    assert bob.reports.upcoming(DebtDirection.PAYABLE, date(2030, 1, 1)).items == []
    assert me.reports.total_balance() > 0
