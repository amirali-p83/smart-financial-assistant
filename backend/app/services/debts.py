"""Debts and receivables, with partial/full settlement.

Rules implemented: R-09 (creating a debt is not paying it), R-10 (partial/full settlement),
R-11 (cash direction), R-19 (atomicity), R-20 (void), R-15 (optional P&L recognition).
Concurrency: every change of a debt first takes `SELECT … FOR UPDATE` on the debt row.
"""

import uuid
from datetime import date

from sqlalchemy import select

from app.domain.enums import (
    CategoryKind,
    ChequeStatus,
    DebtDirection,
    DebtOrigin,
    DebtStatus,
    TransactionKind,
)
from app.domain.errors import Conflict, NotFound, RuleViolation
from app.domain.money import validate_amount_rial
from app.models import Cheque, Debt, DebtSettlement, Transaction
from app.services.base import ServiceBase, snapshot
from app.services.ledger import (
    any_negative_balance,
    post_transaction,
    reverse_transaction,
    transaction_view,
)
from app.services.schemas import (
    CreateDebt,
    DebtDetail,
    DebtResult,
    DebtView,
    SettleDebt,
    SettlementView,
)

DEBT_FIELDS = ("id", "direction", "original_amount_rial", "settled_amount_rial", "status")


def derive_status(original: int, settled: int) -> DebtStatus:
    if settled <= 0:
        return DebtStatus.OPEN
    return DebtStatus.SETTLED if settled >= original else DebtStatus.PARTIAL


def debt_view(debt: Debt) -> DebtView:
    return DebtView(
        id=debt.id,
        party_id=debt.party_id,
        direction=debt.direction,
        original_amount_rial=debt.original_amount_rial,
        settled_amount_rial=debt.settled_amount_rial,
        remaining_rial=debt.original_amount_rial - debt.settled_amount_rial,
        issued_on=debt.issued_on,
        due_date=debt.due_date,
        origin=debt.origin,
        recognize_in_pnl=debt.recognize_in_pnl,
        category_id=debt.category_id,
        description=debt.description,
        principal_transaction_id=debt.principal_transaction_id,
        status=debt.status,
    )


def settlement_view(settlement: DebtSettlement) -> SettlementView:
    return SettlementView(
        id=settlement.id,
        debt_id=settlement.debt_id,
        account_id=settlement.account_id,
        transaction_id=settlement.transaction_id,
        amount_rial=settlement.amount_rial,
        paid_on=settlement.paid_on,
        note=settlement.note,
        voided=settlement.voided_at is not None,
    )


def cash_sign(direction: DebtDirection) -> int:
    """R-11: paying a payable takes money out (-1); collecting a receivable brings it in (+1)."""
    return -1 if direction == DebtDirection.PAYABLE else 1


class DebtService(ServiceBase):
    # ------------------------------------------------------------------ create
    def create_debt(self, command: CreateDebt, *, idempotency_key: str | None = None) -> DebtResult:
        return self.execute(
            "debts.create_debt",
            command,
            idempotency_key,
            DebtResult,
            lambda: self._create_debt(command),
        )

    def _create_debt(self, command: CreateDebt) -> DebtResult:
        amount = validate_amount_rial(command.amount_rial)
        self.require_not_future(command.issued_on, "issued_on")
        self.usable_party(command.party_id)
        if command.due_date is not None and command.due_date < command.issued_on:
            raise RuleViolation(
                "سررسید نمی‌تواند قبل از تاریخ ایجاد باشد.",
                code="VALIDATION_ERROR",
                details=[{"field": "due_date", "issue": "before_issue_date"}],
            )
        if command.recognize_in_pnl != (command.category_id is not None):
            raise RuleViolation(
                "شناسایی در سود و زیان و دسته‌بندی باید با هم تعیین شوند.",
                code="CATEGORY_REQUIRED",
                details=[{"field": "category_id", "issue": "must_match_recognize_in_pnl"}],
            )
        if command.recognize_in_pnl and command.origin == DebtOrigin.LOAN:
            raise RuleViolation("وام درآمد یا هزینه نیست.", code="LOAN_NOT_IN_PNL")
        if command.category_id is not None:
            self.category_of_kind(
                command.category_id,
                CategoryKind.INCOME
                if command.direction == DebtDirection.RECEIVABLE
                else CategoryKind.EXPENSE,
            )
        if command.principal_account_id is not None and command.origin != DebtOrigin.LOAN:
            raise RuleViolation(
                "فقط برای وام می‌توان حساب دریافت/پرداخت اصل را تعیین کرد.",
                code="VALIDATION_ERROR",
                details=[{"field": "principal_account_id", "issue": "only_for_loans"}],
            )

        principal = None
        touched: set[uuid.UUID] = set()
        if command.principal_account_id is not None:
            self.usable_account(command.principal_account_id)
            principal = post_transaction(
                self.session,
                user_id=self.user_id,
                kind=TransactionKind.DEBT_PRINCIPAL,
                amount_rial=amount,
                occurred_on=command.issued_on,
                # Borrowing brings money in; lending takes it out.
                entries=[(command.principal_account_id, -cash_sign(command.direction) * amount)],
                party_id=command.party_id,
                description=command.description,
                source=self.ctx.source,
            )
            touched.add(command.principal_account_id)

        debt = Debt(
            user_id=self.user_id,
            party_id=command.party_id,
            direction=command.direction,
            original_amount_rial=amount,
            settled_amount_rial=0,
            issued_on=command.issued_on,
            due_date=command.due_date,
            origin=command.origin,
            recognize_in_pnl=command.recognize_in_pnl,
            category_id=command.category_id,
            description=command.description,
            principal_transaction_id=principal.id if principal else None,
            status=DebtStatus.OPEN,
        )
        self.session.add(debt)
        self.session.flush()
        self.audit("debt.create", "debt", debt.id, after=snapshot(debt, *DEBT_FIELDS))
        return DebtResult(
            debt=debt_view(debt),
            transaction=transaction_view(self.session, principal) if principal else None,
            negative_balance_warning=any_negative_balance(self.session, self.user_id, touched),
        )

    # ------------------------------------------------------------------ settle
    def settle_debt(
        self, debt_id: uuid.UUID, command: SettleDebt, *, idempotency_key: str | None = None
    ) -> DebtResult:
        def operation() -> DebtResult:
            debt: Debt = self.get_owned(Debt, debt_id, lock=True)
            settlement, tx = self.settle_in_tx(
                debt,
                amount=command.amount_rial,
                account_id=command.account_id,
                paid_on=command.paid_on,
                note=command.note,
                kind=TransactionKind.DEBT_SETTLEMENT,
            )
            warn = debt.direction == DebtDirection.PAYABLE and any_negative_balance(
                self.session, self.user_id, {command.account_id}
            )
            return DebtResult(
                debt=debt_view(debt),
                settlement=settlement_view(settlement),
                transaction=transaction_view(self.session, tx),
                negative_balance_warning=warn,
            )

        return self.execute(
            f"debts.settle_debt:{debt_id}", command, idempotency_key, DebtResult, operation
        )

    def settle_in_tx(
        self,
        debt: Debt,
        *,
        amount: int,
        account_id: uuid.UUID,
        paid_on: date,
        note: str | None,
        kind: TransactionKind,
    ) -> tuple[DebtSettlement, Transaction]:
        """Record a settlement. The caller owns the transaction and holds the debt row lock."""
        amount = validate_amount_rial(amount)
        if debt.status == DebtStatus.CANCELLED:
            raise RuleViolation("این بدهی لغو شده است.", code="DEBT_NOT_OPEN")
        remaining = debt.original_amount_rial - debt.settled_amount_rial
        if amount > remaining:
            raise RuleViolation(
                "مبلغ پرداخت از مانده بدهی بیشتر است.",
                code="OVERPAYMENT",
                details=[
                    {
                        "field": "amount_rial",
                        "issue": "exceeds_remaining",
                        "remaining_rial": remaining,
                    }
                ],
            )
        self.require_not_future(paid_on, "paid_on")
        if paid_on < debt.issued_on:
            raise RuleViolation(
                "تاریخ تسویه نمی‌تواند قبل از تاریخ ایجاد بدهی باشد.",
                code="VALIDATION_ERROR",
                details=[{"field": "paid_on", "issue": "before_issue_date"}],
            )
        self.usable_account(account_id)
        before = snapshot(debt, *DEBT_FIELDS)
        tx = post_transaction(
            self.session,
            user_id=self.user_id,
            kind=kind,
            amount_rial=amount,
            occurred_on=paid_on,
            entries=[(account_id, cash_sign(debt.direction) * amount)],
            party_id=debt.party_id,
            description=note,
            source=self.ctx.source,
        )
        settlement = DebtSettlement(
            user_id=self.user_id,
            debt_id=debt.id,
            account_id=account_id,
            transaction_id=tx.id,
            amount_rial=amount,
            paid_on=paid_on,
            note=note,
        )
        self.session.add(settlement)
        debt.settled_amount_rial += amount
        debt.status = derive_status(debt.original_amount_rial, debt.settled_amount_rial)
        self.session.flush()
        self.audit(
            "debt.settle", "debt", debt.id, before=before, after=snapshot(debt, *DEBT_FIELDS)
        )
        return settlement, tx

    # -------------------------------------------------------------------- void
    def void_settlement(
        self,
        debt_id: uuid.UUID,
        settlement_id: uuid.UUID,
        *,
        reason: str | None = None,
        idempotency_key: str | None = None,
    ) -> DebtResult:
        def operation() -> DebtResult:
            debt: Debt = self.get_owned(Debt, debt_id, lock=True)
            settlement: DebtSettlement = self.get_owned(DebtSettlement, settlement_id, lock=True)
            if settlement.debt_id != debt.id:
                raise NotFound()
            linked = self.session.execute(
                select(Cheque.id).where(
                    Cheque.user_id == self.user_id,
                    Cheque.clearing_transaction_id == settlement.transaction_id,
                )
            ).first()
            if linked is not None:
                raise RuleViolation(
                    "این تسویه از وصول چک ایجاد شده؛ از بخش چک‌ها برگردانده شود.",
                    code="CANNOT_VOID_DIRECTLY",
                )
            reversal = self.void_settlement_in_tx(debt, settlement, reason=reason)
            return DebtResult(
                debt=debt_view(debt),
                settlement=settlement_view(settlement),
                transaction=transaction_view(self.session, reversal),
            )

        return self.execute(
            f"debts.void_settlement:{settlement_id}", None, idempotency_key, DebtResult, operation
        )

    def void_settlement_in_tx(
        self, debt: Debt, settlement: DebtSettlement, *, reason: str | None
    ) -> Transaction:
        """Void a settlement. The caller owns the transaction and holds the debt row lock."""
        if settlement.voided_at is not None:
            raise Conflict("این تسویه قبلاً ابطال شده است.", code="ALREADY_VOIDED")
        before = snapshot(debt, *DEBT_FIELDS)
        tx: Transaction = self.get_owned(Transaction, settlement.transaction_id, lock=True)
        reversal = reverse_transaction(
            self.session, tx, reason=reason, now=self.now(), source=self.ctx.source
        )
        settlement.voided_at = self.now()
        debt.settled_amount_rial -= settlement.amount_rial
        debt.status = derive_status(debt.original_amount_rial, debt.settled_amount_rial)
        self.session.flush()
        self.audit(
            "debt.settlement.void",
            "debt",
            debt.id,
            before=before,
            after=snapshot(debt, *DEBT_FIELDS),
        )
        return reversal

    # ------------------------------------------------------------------ cancel
    def cancel_debt(self, debt_id: uuid.UUID, *, idempotency_key: str | None = None) -> DebtResult:
        def operation() -> DebtResult:
            debt: Debt = self.get_owned(Debt, debt_id, lock=True)
            if debt.status == DebtStatus.CANCELLED:
                raise Conflict(
                    "این بدهی قبلاً لغو شده است.",
                    code="INVALID_STATE_TRANSITION",
                    details=[{"from": "cancelled", "to": "cancelled"}],
                )
            if debt.settled_amount_rial > 0:
                raise RuleViolation(
                    "بدهی دارای تسویه را نمی‌توان لغو کرد؛ ابتدا تسویه‌ها را ابطال کنید.",
                    code="DEBT_HAS_SETTLEMENTS",
                )
            pending = self.session.execute(
                select(Cheque.id).where(
                    Cheque.user_id == self.user_id,
                    Cheque.debt_id == debt.id,
                    Cheque.status == ChequeStatus.PENDING,
                )
            ).first()
            if pending is not None:
                raise RuleViolation(
                    "ابتدا چک‌های در جریان مرتبط با این بدهی را لغو یا برگشت بزنید.",
                    code="DEBT_HAS_PENDING_CHEQUES",
                )
            before = snapshot(debt, *DEBT_FIELDS)
            reversal = None
            if debt.principal_transaction_id is not None:
                principal: Transaction = self.get_owned(
                    Transaction, debt.principal_transaction_id, lock=True
                )
                reversal = reverse_transaction(
                    self.session,
                    principal,
                    reason="لغو وام",
                    now=self.now(),
                    source=self.ctx.source,
                )
            debt.status = DebtStatus.CANCELLED
            self.session.flush()
            self.audit(
                "debt.cancel", "debt", debt.id, before=before, after=snapshot(debt, *DEBT_FIELDS)
            )
            return DebtResult(
                debt=debt_view(debt),
                transaction=transaction_view(self.session, reversal) if reversal else None,
            )

        return self.execute(
            f"debts.cancel_debt:{debt_id}", None, idempotency_key, DebtResult, operation
        )

    # -------------------------------------------------------------------- read
    def get_debt(self, debt_id: uuid.UUID) -> DebtView:
        with self.read():
            return debt_view(self.get_owned(Debt, debt_id))

    def get_debt_detail(self, debt_id: uuid.UUID) -> DebtDetail:
        with self.read():
            debt: Debt = self.get_owned(Debt, debt_id)
            rows = self.session.execute(
                select(DebtSettlement)
                .where(DebtSettlement.user_id == self.user_id, DebtSettlement.debt_id == debt_id)
                .order_by(DebtSettlement.paid_on, DebtSettlement.created_at)
            )
            return DebtDetail(
                debt=debt_view(debt), settlements=[settlement_view(s) for s in rows.scalars()]
            )

    def list_settlements(self, debt_id: uuid.UUID) -> list[SettlementView]:
        with self.read():
            self.get_owned(Debt, debt_id)
            rows = self.session.execute(
                select(DebtSettlement)
                .where(DebtSettlement.user_id == self.user_id, DebtSettlement.debt_id == debt_id)
                .order_by(DebtSettlement.paid_on, DebtSettlement.created_at)
            )
            return [settlement_view(s) for s in rows.scalars()]

    def list_debts(
        self,
        *,
        direction: DebtDirection | None = None,
        status: DebtStatus | None = None,
        party_id: uuid.UUID | None = None,
        due_before: date | None = None,
    ) -> list[DebtView]:
        with self.read():
            statement = select(Debt).where(Debt.user_id == self.user_id)
            if direction is not None:
                statement = statement.where(Debt.direction == direction)
            if status is not None:
                statement = statement.where(Debt.status == status)
            if party_id is not None:
                statement = statement.where(Debt.party_id == party_id)
            if due_before is not None:
                statement = statement.where(Debt.due_date <= due_before)
            rows = self.session.execute(
                statement.order_by(Debt.due_date.asc().nulls_last(), Debt.created_at)
            )
            return [debt_view(d) for d in rows.scalars()]
