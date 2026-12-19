"""R-18 idempotency (TC-22, TC-23) and R-19 atomicity (TC-24)."""

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.domain.enums import CategoryKind, ChequeStatus, DebtDirection, TransactionKind
from app.domain.errors import Conflict, RuleViolation
from app.models import DebtSettlement, IdempotencyKey, LedgerEntry, Transaction
from app.services.ledger import LedgerService
from app.services.schemas import (
    ClearCheque,
    CreateCheque,
    CreateDebt,
    CreateTransaction,
    CreateTransfer,
    SettleDebt,
)
from tests.services.actors import FIXED_NOW, Actor, D

pytestmark = pytest.mark.integration


def count(me: Actor, model: type) -> int:
    n = me.session.execute(
        select(func.count()).select_from(model).where(model.user_id == me.user_id)  # type: ignore[attr-defined]
    ).scalar_one()
    me.session.rollback()
    return int(n)


def income_command(me: Actor, amount: int = 1_000_000) -> CreateTransaction:
    return CreateTransaction(
        kind=TransactionKind.INCOME,
        amount_rial=amount,
        account_id=me.account(),
        category_id=me.category(CategoryKind.INCOME),
        occurred_on=D,
    )


# ------------------------------------------------------------------------ TC-22
def test_tc22_repeating_a_request_returns_the_same_result_without_a_new_row(me: Actor) -> None:
    command = income_command(me)
    first = me.ledger.create_transaction(command, idempotency_key="key-0001")
    second = me.ledger.create_transaction(command, idempotency_key="key-0001")
    assert second == first
    assert count(me, Transaction) == 1
    assert me.balance(command.account_id) == 1_000_000  # booked once


def test_tc22_the_same_key_with_a_different_body_is_a_conflict(me: Actor) -> None:
    command = income_command(me)
    me.ledger.create_transaction(command, idempotency_key="key-0001")
    changed = command.model_copy(update={"amount_rial": 2_000_000})
    with pytest.raises(Conflict) as error:
        me.ledger.create_transaction(changed, idempotency_key="key-0001")
    assert error.value.code == "IDEMPOTENCY_KEY_REUSED"
    assert count(me, Transaction) == 1


def test_tc22_keys_are_scoped_per_endpoint_and_per_user(me: Actor, make_actor) -> None:  # type: ignore[no-untyped-def]
    other = make_actor()
    a, b = me.account(), me.account()
    transfer = CreateTransfer(from_account_id=a, to_account_id=b, amount_rial=5, occurred_on=D)
    income = income_command(me)
    me.ledger.create_transfer(transfer, idempotency_key="shared-key")
    me.ledger.create_transaction(
        income, idempotency_key="shared-key"
    )  # other endpoint: independent
    other.ledger.create_transaction(
        income_command(other), idempotency_key="shared-key"
    )  # other user
    assert count(me, Transaction) == 2 and count(other, Transaction) == 1


def test_tc22_a_failed_request_does_not_consume_the_key(me: Actor) -> None:
    command = income_command(me)
    bad = command.model_copy(update={"amount_rial": 0})
    with pytest.raises(RuleViolation):
        me.ledger.create_transaction(bad, idempotency_key="retry-key1")
    assert count(me, IdempotencyKey) == 0
    result = me.ledger.create_transaction(command, idempotency_key="retry-key1")
    assert result.transaction.amount_rial == 1_000_000
    assert count(me, IdempotencyKey) == 1


def test_tc22_expired_keys_can_be_reused(me: Actor) -> None:
    command = income_command(me)
    me.ledger.create_transaction(command, idempotency_key="old-key-1")
    later = LedgerService(
        me.session, replace(me.ctx, clock=lambda: FIXED_NOW + timedelta(hours=25))
    )
    changed = command.model_copy(update={"amount_rial": 7})
    result = later.create_transaction(changed, idempotency_key="old-key-1")
    assert result.transaction.amount_rial == 7
    assert count(me, Transaction) == 2


def test_tc22_settlement_replay_books_the_payment_once(me: Actor) -> None:
    cash = me.account(opening=10_000)
    debt = me.debts.create_debt(
        CreateDebt(
            party_id=me.party(), direction=DebtDirection.PAYABLE, amount_rial=1_000, issued_on=D
        )
    ).debt
    command = SettleDebt(amount_rial=400, account_id=cash, paid_on=D)
    first = me.debts.settle_debt(debt.id, command, idempotency_key="pay-key-1")
    again = me.debts.settle_debt(debt.id, command, idempotency_key="pay-key-1")
    assert again == first
    assert me.debts.get_debt(debt.id).remaining_rial == 600
    assert count(me, DebtSettlement) == 1 and me.balance(cash) == 9_600


def test_tc22_void_replay_does_not_report_already_voided(me: Actor) -> None:
    cash = me.account()
    tx = me.income(10, cash).transaction
    first = me.ledger.void_transaction(tx.id, idempotency_key="void-key-1")
    again = me.ledger.void_transaction(tx.id, idempotency_key="void-key-1")
    assert again == first
    assert me.balance(cash) == 0


@pytest.mark.parametrize("bad_key", ["short", "has space in it", "x" * 129, "ключ-ключ-ключ", ""])
def test_tc22_malformed_keys_are_rejected_before_anything_happens(me: Actor, bad_key: str) -> None:
    with pytest.raises(RuleViolation) as error:
        me.ledger.create_transaction(income_command(me), idempotency_key=bad_key)
    assert error.value.code == "VALIDATION_ERROR"
    assert error.value.details[0]["field"] == "Idempotency-Key"
    assert count(me, Transaction) == 0 and count(me, IdempotencyKey) == 0


def test_tc22_a_uuid_is_a_valid_key(me: Actor) -> None:
    import uuid

    me.ledger.create_transaction(income_command(me), idempotency_key=str(uuid.uuid4()))
    assert count(me, Transaction) == 1


# ------------------------------------------------------------------------ TC-23
def test_tc23_concurrent_requests_with_one_key_create_exactly_one_transaction(me: Actor) -> None:
    command = income_command(me)
    workers = 8
    actors = [me.clone() for _ in range(workers)]
    barrier = threading.Barrier(workers)

    def attempt(actor: Actor) -> str:
        barrier.wait()
        return str(
            actor.ledger.create_transaction(command, idempotency_key="race-key-1").transaction.id
        )

    with ThreadPoolExecutor(workers) as pool:
        ids = list(pool.map(attempt, actors))
    for actor in actors:
        actor.close()

    assert len(set(ids)) == 1
    assert count(me, Transaction) == 1
    assert me.balance(command.account_id) == 1_000_000


def test_tc23_concurrent_requests_with_one_key_but_different_bodies(me: Actor) -> None:
    base = income_command(me)
    workers = 6
    actors = [me.clone() for _ in range(workers)]
    barrier = threading.Barrier(workers)

    def attempt(args: tuple[Actor, int]) -> str:
        actor, amount = args
        barrier.wait()
        try:
            actor.ledger.create_transaction(
                base.model_copy(update={"amount_rial": amount}), idempotency_key="race-key-2"
            )
        except Conflict as error:
            return error.code
        return "ok"

    with ThreadPoolExecutor(workers) as pool:
        outcomes = list(pool.map(attempt, [(a, 100 + i) for i, a in enumerate(actors)]))
    for actor in actors:
        actor.close()
    assert outcomes.count("ok") == 1
    assert outcomes.count("IDEMPOTENCY_KEY_REUSED") == workers - 1
    assert count(me, Transaction) == 1


# ------------------------------------------------------------------------ TC-24
def test_tc24_failure_between_the_two_rows_of_a_transfer_leaves_nothing_behind(
    me: Actor, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import ledger

    a, b = me.account(opening=1_000), me.account()
    real = ledger._add_entry
    calls = {"n": 0}

    def failing(*args: object, **kwargs: object) -> None:
        calls["n"] += 1
        if calls["n"] == 2:  # the destination entry
            raise RuntimeError("injected failure")
        real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(ledger, "_add_entry", failing)
    with pytest.raises(RuntimeError, match="injected"):
        me.ledger.create_transfer(
            CreateTransfer(from_account_id=a, to_account_id=b, amount_rial=400, occurred_on=D),
            idempotency_key="atomic-key-1",
        )
    monkeypatch.undo()

    assert count(me, Transaction) == 0 and count(me, LedgerEntry) == 0
    assert (me.balance(a), me.balance(b)) == (1_000, 0)
    assert count(me, IdempotencyKey) == 0  # the key was rolled back with everything else


def test_tc24_failure_after_a_settlement_row_is_written_rolls_back_the_whole_payment(
    me: Actor, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import debts

    cash = me.account(opening=1_000)
    debt = me.debts.create_debt(
        CreateDebt(
            party_id=me.party(), direction=DebtDirection.PAYABLE, amount_rial=500, issued_on=D
        )
    ).debt

    def boom(*args: object) -> None:
        raise RuntimeError("injected failure")

    monkeypatch.setattr(debts, "derive_status", boom)
    with pytest.raises(RuntimeError, match="injected"):
        me.debts.settle_debt(debt.id, SettleDebt(amount_rial=200, account_id=cash, paid_on=D))
    monkeypatch.undo()

    assert count(me, DebtSettlement) == 0
    assert count(me, Transaction) == 0
    assert me.balance(cash) == 1_000
    assert me.debts.get_debt(debt.id).settled_amount_rial == 0


def test_tc24_failure_while_clearing_a_cheque_keeps_it_pending(
    me: Actor, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import cheques

    bank = me.account(opening=1_000)
    supplier = me.party()
    debt = me.debts.create_debt(
        CreateDebt(party_id=supplier, direction=DebtDirection.PAYABLE, amount_rial=500, issued_on=D)
    ).debt
    cheque = me.cheques.create_cheque(
        CreateCheque(
            direction="issued",
            party_id=supplier,
            cheque_number="77",
            bank_name="ملی",
            amount_rial=500,
            due_date=D,
            debt_id=debt.id,
        )
    ).cheque

    def boom(*args: object) -> None:
        raise RuntimeError("injected failure")

    monkeypatch.setattr(cheques, "debt_view", boom)
    with pytest.raises(RuntimeError, match="injected"):
        me.cheques.clear_cheque(cheque.id, ClearCheque(cleared_on=D, account_id=bank))
    monkeypatch.undo()

    assert me.cheques.get_cheque(cheque.id).status == ChequeStatus.PENDING
    assert me.debts.get_debt(debt.id).remaining_rial == 500
    assert me.balance(bank) == 1_000
    assert count(me, Transaction) == 0
