"""Cheques and their lifecycle (R-12, R-13).

pending → cleared | bounced | cancelled; cleared → pending only through `revert_clearing`.
Only clearing moves money. A cheque linked to a debt settles that debt when cleared; a cheque
linked to a category (or given one at clearing time) records an income/expense instead.
"""

import uuid
from datetime import date

from sqlalchemy import select

from app.domain.enums import (
    CategoryKind,
    ChequeDirection,
    ChequeStatus,
    DebtDirection,
    DebtStatus,
    TransactionKind,
)
from app.domain.errors import Conflict, RuleViolation
from app.domain.money import validate_amount_rial
from app.models import Cheque, Debt, DebtSettlement, Transaction
from app.services.base import ServiceBase, snapshot
from app.services.debts import DebtService, debt_view
from app.services.ledger import (
    any_negative_balance,
    post_transaction,
    reverse_transaction,
    transaction_view,
)
from app.services.reference import clean_name
from app.services.schemas import ChequeResult, ChequeView, ClearCheque, CreateCheque

CHEQUE_FIELDS = ("id", "direction", "amount_rial", "status", "debt_id", "category_id", "account_id")

DEBT_DIRECTION_FOR = {
    ChequeDirection.ISSUED: DebtDirection.PAYABLE,
    ChequeDirection.RECEIVED: DebtDirection.RECEIVABLE,
}
CATEGORY_KIND_FOR = {
    ChequeDirection.ISSUED: CategoryKind.EXPENSE,
    ChequeDirection.RECEIVED: CategoryKind.INCOME,
}


def cheque_view(cheque: Cheque) -> ChequeView:
    return ChequeView.model_validate(cheque)


def _bad_transition(current: ChequeStatus, target: ChequeStatus) -> Conflict:
    return Conflict(
        "این تغییر وضعیت برای چک مجاز نیست.",
        code="INVALID_STATE_TRANSITION",
        details=[{"from": current.value, "to": target.value}],
    )


class ChequeService(ServiceBase):
    # ------------------------------------------------------------------ create
    def create_cheque(
        self, command: CreateCheque, *, idempotency_key: str | None = None
    ) -> ChequeResult:
        return self.execute(
            "cheques.create_cheque",
            command,
            idempotency_key,
            ChequeResult,
            lambda: self._create_cheque(command),
        )

    def _create_cheque(self, command: CreateCheque) -> ChequeResult:
        amount = validate_amount_rial(command.amount_rial)
        self.usable_party(command.party_id)
        number = clean_name(command.cheque_number, "cheque_number")
        bank = clean_name(command.bank_name, "bank_name")
        if command.debt_id is not None and command.category_id is not None:
            raise RuleViolation(
                "چک را همزمان نمی‌توان به بدهی و به دسته درآمد/هزینه وصل کرد.",
                code="CHEQUE_PURPOSE_CONFLICT",
            )
        if command.debt_id is not None:
            debt: Debt = self.get_owned(Debt, command.debt_id)
            if debt.status not in (DebtStatus.OPEN, DebtStatus.PARTIAL):
                raise RuleViolation("این بدهی باز نیست.", code="DEBT_NOT_OPEN")
            if (
                debt.direction != DEBT_DIRECTION_FOR[command.direction]
                or debt.party_id != command.party_id
            ):
                raise RuleViolation(
                    "جهت یا طرف حساب چک با بدهی انتخاب‌شده سازگار نیست.",
                    code="CHEQUE_DEBT_MISMATCH",
                )
        if command.category_id is not None:
            self.category_of_kind(command.category_id, CATEGORY_KIND_FOR[command.direction])
        if command.account_id is not None:
            self.usable_account(command.account_id)

        cheque = Cheque(
            user_id=self.user_id,
            party_id=command.party_id,
            direction=command.direction,
            cheque_number=number,
            bank_name=bank,
            amount_rial=amount,
            due_date=command.due_date,
            status=ChequeStatus.PENDING,
            debt_id=command.debt_id,
            category_id=command.category_id,
            account_id=command.account_id,
            description=command.description,
        )
        self.session.add(cheque)
        self.session.flush()
        self.audit("cheque.create", "cheque", cheque.id, after=snapshot(cheque, *CHEQUE_FIELDS))
        return ChequeResult(cheque=cheque_view(cheque))

    # -------------------------------------------------------------------- clear
    def clear_cheque(
        self,
        cheque_id: uuid.UUID,
        command: ClearCheque,
        *,
        idempotency_key: str | None = None,
    ) -> ChequeResult:
        return self.execute(
            f"cheques.clear_cheque:{cheque_id}",
            command,
            idempotency_key,
            ChequeResult,
            lambda: self._clear(cheque_id, command),
        )

    def _clear(self, cheque_id: uuid.UUID, command: ClearCheque) -> ChequeResult:
        cheque: Cheque = self.get_owned(Cheque, cheque_id, lock=True)
        if cheque.status != ChequeStatus.PENDING:
            raise _bad_transition(cheque.status, ChequeStatus.CLEARED)
        self.require_not_future(command.cleared_on, "cleared_on")
        account_id = command.account_id or cheque.account_id
        if account_id is None:
            raise RuleViolation(
                "برای وصول چک باید حساب مشخص شود.",
                code="ACCOUNT_REQUIRED",
                details=[{"field": "account_id", "issue": "required"}],
            )
        self.usable_account(account_id)
        before = snapshot(cheque, *CHEQUE_FIELDS)
        received = cheque.direction == ChequeDirection.RECEIVED
        debt_out = None

        if cheque.debt_id is not None:
            if command.category_id is not None:
                raise RuleViolation(
                    "چک وصل‌شده به بدهی دسته درآمد/هزینه ندارد.", code="CHEQUE_PURPOSE_CONFLICT"
                )
            debt: Debt = self.get_owned(Debt, cheque.debt_id, lock=True)
            _, tx = DebtService(self.session, self.ctx).settle_in_tx(
                debt,
                amount=cheque.amount_rial,
                account_id=account_id,
                paid_on=command.cleared_on,
                note=cheque.description,
                kind=TransactionKind.CHEQUE_CLEARING,
            )
            debt_out = debt_view(debt)
        else:
            category_id = cheque.category_id or command.category_id
            if category_id is None:
                raise RuleViolation(
                    "این چک به بدهی یا دسته‌ای وصل نیست؛ هنگام وصول دسته را انتخاب کنید.",
                    code="CATEGORY_REQUIRED",
                    details=[{"field": "category_id", "issue": "required"}],
                )
            self.category_of_kind(category_id, CATEGORY_KIND_FOR[cheque.direction])
            sign = 1 if received else -1
            tx = post_transaction(
                self.session,
                user_id=self.user_id,
                kind=TransactionKind.INCOME if received else TransactionKind.EXPENSE,
                amount_rial=cheque.amount_rial,
                occurred_on=command.cleared_on,
                entries=[(account_id, sign * cheque.amount_rial)],
                category_id=category_id,
                party_id=cheque.party_id,
                description=cheque.description,
                source=self.ctx.source,
            )
            cheque.category_id = category_id

        cheque.status = ChequeStatus.CLEARED
        cheque.account_id = account_id
        cheque.clearing_transaction_id = tx.id
        cheque.cleared_on = command.cleared_on
        self.session.flush()
        self.audit(
            "cheque.clear",
            "cheque",
            cheque.id,
            before=before,
            after=snapshot(cheque, *CHEQUE_FIELDS),
        )
        return ChequeResult(
            cheque=cheque_view(cheque),
            transaction=transaction_view(self.session, tx),
            debt=debt_out,
            negative_balance_warning=(
                not received and any_negative_balance(self.session, self.user_id, {account_id})
            ),
        )

    # --------------------------------------------------------- bounce / cancel
    def bounce_cheque(
        self, cheque_id: uuid.UUID, *, idempotency_key: str | None = None
    ) -> ChequeResult:
        return self._simple_transition(cheque_id, ChequeStatus.BOUNCED, idempotency_key)

    def cancel_cheque(
        self, cheque_id: uuid.UUID, *, idempotency_key: str | None = None
    ) -> ChequeResult:
        return self._simple_transition(cheque_id, ChequeStatus.CANCELLED, idempotency_key)

    def _simple_transition(
        self, cheque_id: uuid.UUID, target: ChequeStatus, key: str | None
    ) -> ChequeResult:
        def operation() -> ChequeResult:
            cheque: Cheque = self.get_owned(Cheque, cheque_id, lock=True)
            if cheque.status != ChequeStatus.PENDING:
                raise _bad_transition(cheque.status, target)
            before = snapshot(cheque, *CHEQUE_FIELDS)
            cheque.status = target  # no money moves: debts and balances are untouched
            self.session.flush()
            self.audit(
                f"cheque.{target.value}",
                "cheque",
                cheque.id,
                before=before,
                after=snapshot(cheque, *CHEQUE_FIELDS),
            )
            return ChequeResult(cheque=cheque_view(cheque))

        return self.execute(
            f"cheques.{target.value}:{cheque_id}", None, key, ChequeResult, operation
        )

    # --------------------------------------------------------- revert clearing
    def revert_clearing(
        self,
        cheque_id: uuid.UUID,
        *,
        reason: str | None = None,
        idempotency_key: str | None = None,
    ) -> ChequeResult:
        def operation() -> ChequeResult:
            cheque: Cheque = self.get_owned(Cheque, cheque_id, lock=True)
            if cheque.status != ChequeStatus.CLEARED or cheque.clearing_transaction_id is None:
                raise _bad_transition(cheque.status, ChequeStatus.PENDING)
            before = snapshot(cheque, *CHEQUE_FIELDS)
            debt_out = None
            if cheque.debt_id is not None:
                debt: Debt = self.get_owned(Debt, cheque.debt_id, lock=True)
                settlement: DebtSettlement = self.session.execute(
                    select(DebtSettlement)
                    .where(
                        DebtSettlement.user_id == self.user_id,
                        DebtSettlement.transaction_id == cheque.clearing_transaction_id,
                    )
                    .with_for_update()
                ).scalar_one()
                reversal = DebtService(self.session, self.ctx).void_settlement_in_tx(
                    debt, settlement, reason=reason
                )
                debt_out = debt_view(debt)
            else:
                tx: Transaction = self.get_owned(
                    Transaction, cheque.clearing_transaction_id, lock=True
                )
                reversal = reverse_transaction(
                    self.session, tx, reason=reason, now=self.now(), source=self.ctx.source
                )
            cheque.status = ChequeStatus.PENDING
            cheque.clearing_transaction_id = None
            cheque.cleared_on = None
            self.session.flush()
            self.audit(
                "cheque.revert_clearing",
                "cheque",
                cheque.id,
                before=before,
                after=snapshot(cheque, *CHEQUE_FIELDS),
            )
            return ChequeResult(
                cheque=cheque_view(cheque),
                transaction=transaction_view(self.session, reversal),
                debt=debt_out,
            )

        return self.execute(
            f"cheques.revert_clearing:{cheque_id}", None, idempotency_key, ChequeResult, operation
        )

    # -------------------------------------------------------------------- read
    def get_cheque(self, cheque_id: uuid.UUID) -> ChequeView:
        with self.read():
            return cheque_view(self.get_owned(Cheque, cheque_id))

    def list_cheques(
        self,
        *,
        direction: ChequeDirection | None = None,
        status: ChequeStatus | None = None,
        due_before: date | None = None,
    ) -> list[ChequeView]:
        with self.read():
            statement = select(Cheque).where(Cheque.user_id == self.user_id)
            if direction is not None:
                statement = statement.where(Cheque.direction == direction)
            if status is not None:
                statement = statement.where(Cheque.status == status)
            if due_before is not None:
                statement = statement.where(Cheque.due_date <= due_before)
            rows = self.session.execute(statement.order_by(Cheque.due_date, Cheque.created_at))
            return [cheque_view(c) for c in rows.scalars()]
