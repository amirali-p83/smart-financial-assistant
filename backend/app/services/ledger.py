"""Ledger primitives (used by every service) and the LedgerService.

Rules implemented here: R-05 (balance), R-06 (income/expense), R-07 (transfer),
R-19 (atomic multi-row operations), R-20 (void by reversal, never delete).
"""

import uuid
from datetime import date, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.domain.enums import (
    CategoryKind,
    Source,
    TransactionKind,
    TransactionStatus,
)
from app.domain.errors import Conflict, RuleViolation
from app.domain.jalali import format_jalali
from app.domain.money import validate_amount_rial
from app.models import Account, Cheque, LedgerEntry, Party, Transaction
from app.services.base import ServiceBase, snapshot
from app.services.schemas import (
    CreateTransaction,
    CreateTransfer,
    EntryView,
    TransactionPage,
    TransactionResult,
    TransactionView,
    UpdateTransactionDetails,
)

# Kinds whose cash effect belongs to a debt/cheque: they are undone through that domain object.
INDIRECT_KINDS = frozenset(
    {
        TransactionKind.DEBT_PRINCIPAL,
        TransactionKind.DEBT_SETTLEMENT,
        TransactionKind.CHEQUE_CLEARING,
        TransactionKind.REVERSAL,
    }
)
TX_FIELDS = ("id", "kind", "amount_rial", "occurred_on", "category_id", "party_id", "status")


# --------------------------------------------------------------------------- primitives
def _add_entry(
    session: Session, user_id: uuid.UUID, tx_id: uuid.UUID, account_id: uuid.UUID, signed: int
) -> None:
    session.add(
        LedgerEntry(
            user_id=user_id, transaction_id=tx_id, account_id=account_id, amount_rial=signed
        )
    )
    session.flush()


def post_transaction(
    session: Session,
    *,
    user_id: uuid.UUID,
    kind: TransactionKind,
    amount_rial: int,
    occurred_on: date,
    entries: list[tuple[uuid.UUID, int]],
    source: Source,
    category_id: uuid.UUID | None = None,
    party_id: uuid.UUID | None = None,
    description: str | None = None,
) -> Transaction:
    """Insert a transaction header and its ledger entries (consistency is checked at COMMIT)."""
    validate_amount_rial(amount_rial)
    tx = Transaction(
        user_id=user_id,
        kind=kind,
        amount_rial=amount_rial,
        occurred_on=occurred_on,
        category_id=category_id,
        party_id=party_id,
        description=description,
        status=TransactionStatus.POSTED,
        source=source,
    )
    session.add(tx)
    session.flush()
    for account_id, signed in entries:
        _add_entry(session, user_id, tx.id, account_id, signed)
    return tx


def reverse_transaction(
    session: Session, tx: Transaction, *, reason: str | None, now: datetime, source: Source
) -> Transaction:
    """Void `tx`: mark it voided and post a mirror transaction (dated like the original)."""
    entries = (
        session.execute(
            select(LedgerEntry).where(LedgerEntry.transaction_id == tx.id).order_by(LedgerEntry.id)
        )
        .scalars()
        .all()
    )
    reversal = Transaction(
        user_id=tx.user_id,
        kind=TransactionKind.REVERSAL,
        amount_rial=tx.amount_rial,
        occurred_on=tx.occurred_on,
        party_id=tx.party_id,
        description=reason,
        status=TransactionStatus.POSTED,
        reverses_transaction_id=tx.id,
        source=source,
    )
    session.add(reversal)
    session.flush()
    for entry in entries:
        _add_entry(session, tx.user_id, reversal.id, entry.account_id, -entry.amount_rial)
    tx.status = TransactionStatus.VOIDED
    tx.voided_at = now
    tx.void_reason = reason
    session.flush()
    return reversal


def account_balance(session: Session, user_id: uuid.UUID, account_id: uuid.UUID) -> int:
    """R-05: opening balance + sum of all ledger entries."""
    opening = session.execute(
        select(Account.opening_balance_rial).where(
            Account.user_id == user_id, Account.id == account_id
        )
    ).scalar_one()
    total = session.execute(
        select(func.coalesce(func.sum(LedgerEntry.amount_rial), 0)).where(
            LedgerEntry.user_id == user_id, LedgerEntry.account_id == account_id
        )
    ).scalar_one()
    return int(opening) + int(total)


def any_negative_balance(session: Session, user_id: uuid.UUID, account_ids: set[uuid.UUID]) -> bool:
    return any(account_balance(session, user_id, a) < 0 for a in account_ids)


def transaction_view(session: Session, tx: Transaction) -> TransactionView:
    entries = (
        session.execute(
            select(LedgerEntry)
            .where(LedgerEntry.transaction_id == tx.id)
            .order_by(LedgerEntry.amount_rial)
        )
        .scalars()
        .all()
    )
    return TransactionView(
        id=tx.id,
        kind=tx.kind,
        amount_rial=tx.amount_rial,
        occurred_on=tx.occurred_on,
        occurred_on_jalali=format_jalali(tx.occurred_on),
        description=tx.description,
        category_id=tx.category_id,
        party_id=tx.party_id,
        status=tx.status,
        reverses_transaction_id=tx.reverses_transaction_id,
        source=tx.source,
        created_at=tx.created_at,
        entries=[EntryView(account_id=e.account_id, amount_rial=e.amount_rial) for e in entries],
    )


# ----------------------------------------------------------------------------- service
class LedgerService(ServiceBase):
    # -- validation helpers (shared with Debt/Cheque services through ServiceBase users)
    def create_transaction(
        self, command: CreateTransaction, *, idempotency_key: str | None = None
    ) -> TransactionResult:
        return self.execute(
            "ledger.create_transaction",
            command,
            idempotency_key,
            TransactionResult,
            lambda: self._create_transaction(command),
        )

    def _create_transaction(self, command: CreateTransaction) -> TransactionResult:
        amount = validate_amount_rial(command.amount_rial)
        self.require_not_future(command.occurred_on, "occurred_on")
        self.usable_account(command.account_id)
        self.usable_party(command.party_id)
        is_income = command.kind == TransactionKind.INCOME
        self.category_of_kind(
            command.category_id, CategoryKind.INCOME if is_income else CategoryKind.EXPENSE
        )
        tx = post_transaction(
            self.session,
            user_id=self.user_id,
            kind=command.kind,
            amount_rial=amount,
            occurred_on=command.occurred_on,
            entries=[(command.account_id, amount if is_income else -amount)],
            category_id=command.category_id,
            party_id=command.party_id,
            description=command.description,
            source=self.ctx.source,
        )
        self.audit(
            f"transaction.{command.kind.value}.create",
            "transaction",
            tx.id,
            after=snapshot(tx, *TX_FIELDS),
        )
        warn = not is_income and any_negative_balance(
            self.session, self.user_id, {command.account_id}
        )
        return TransactionResult(
            transaction=transaction_view(self.session, tx), negative_balance_warning=warn
        )

    def create_transfer(
        self, command: CreateTransfer, *, idempotency_key: str | None = None
    ) -> TransactionResult:
        return self.execute(
            "ledger.create_transfer",
            command,
            idempotency_key,
            TransactionResult,
            lambda: self._create_transfer(command),
        )

    def _create_transfer(self, command: CreateTransfer) -> TransactionResult:
        amount = validate_amount_rial(command.amount_rial)
        self.require_not_future(command.occurred_on, "occurred_on")
        if command.from_account_id == command.to_account_id:
            raise RuleViolation("حساب مبدأ و مقصد نباید یکی باشد.", code="SAME_ACCOUNT_TRANSFER")
        self.usable_account(command.from_account_id)
        self.usable_account(command.to_account_id)
        tx = post_transaction(
            self.session,
            user_id=self.user_id,
            kind=TransactionKind.TRANSFER,
            amount_rial=amount,
            occurred_on=command.occurred_on,
            entries=[(command.from_account_id, -amount), (command.to_account_id, amount)],
            description=command.description,
            source=self.ctx.source,
        )
        self.audit(
            "transaction.transfer.create", "transaction", tx.id, after=snapshot(tx, *TX_FIELDS)
        )
        warn = any_negative_balance(self.session, self.user_id, {command.from_account_id})
        return TransactionResult(
            transaction=transaction_view(self.session, tx), negative_balance_warning=warn
        )

    def void_transaction(
        self,
        transaction_id: uuid.UUID,
        *,
        reason: str | None = None,
        idempotency_key: str | None = None,
    ) -> TransactionResult:
        return self.execute(
            "ledger.void_transaction",
            None,
            idempotency_key,
            TransactionResult,
            lambda: self._void(transaction_id, reason),
        )

    def _locked_voidable(self, transaction_id: uuid.UUID) -> Transaction:
        tx: Transaction = self.get_owned(Transaction, transaction_id, lock=True)
        if tx.status == TransactionStatus.VOIDED:
            raise Conflict("این عملیات قبلاً ابطال شده است.", code="ALREADY_VOIDED")
        linked_cheque = self.session.execute(
            select(Cheque.id).where(
                Cheque.user_id == self.user_id, Cheque.clearing_transaction_id == tx.id
            )
        ).first()
        if tx.kind in INDIRECT_KINDS or linked_cheque is not None:
            raise RuleViolation(
                "این عملیات باید از طریق بدهی یا چک مربوطه ابطال شود.", code="CANNOT_VOID_DIRECTLY"
            )
        return tx

    def _void(self, transaction_id: uuid.UUID, reason: str | None) -> TransactionResult:
        tx = self._locked_voidable(transaction_id)
        before = snapshot(tx, *TX_FIELDS)
        reversal = reverse_transaction(
            self.session, tx, reason=reason, now=self.now(), source=self.ctx.source
        )
        self.audit(
            "transaction.void", "transaction", tx.id, before=before, after=snapshot(tx, *TX_FIELDS)
        )
        return TransactionResult(
            transaction=transaction_view(self.session, tx),
            reversal=transaction_view(self.session, reversal),
        )

    def replace_transaction(
        self,
        transaction_id: uuid.UUID,
        replacement: CreateTransaction | CreateTransfer,
        *,
        idempotency_key: str | None = None,
    ) -> TransactionResult:
        """Edit amount/account/date: void the original and post the new version atomically."""
        return self.execute(
            "ledger.replace_transaction",
            replacement,
            idempotency_key,
            TransactionResult,
            lambda: self._replace(transaction_id, replacement),
        )

    def _replace(
        self, transaction_id: uuid.UUID, replacement: CreateTransaction | CreateTransfer
    ) -> TransactionResult:
        original = self._locked_voidable(transaction_id)
        new_kind = (
            replacement.kind
            if isinstance(replacement, CreateTransaction)
            else TransactionKind.TRANSFER
        )
        if new_kind != original.kind:
            raise RuleViolation(
                "نوع عملیات جایگزین باید با عملیات اصلی یکسان باشد.", code="VALIDATION_ERROR"
            )
        reversal = reverse_transaction(
            self.session, original, reason="replaced", now=self.now(), source=self.ctx.source
        )
        created = (
            self._create_transaction(replacement)
            if isinstance(replacement, CreateTransaction)
            else self._create_transfer(replacement)
        )
        self.audit(
            "transaction.replace",
            "transaction",
            original.id,
            before=snapshot(original, *TX_FIELDS),
            after={"replaced_by": str(created.transaction.id)},
        )
        return TransactionResult(
            transaction=created.transaction,
            reversal=transaction_view(self.session, reversal),
            negative_balance_warning=created.negative_balance_warning,
        )

    def update_details(
        self,
        transaction_id: uuid.UUID,
        command: UpdateTransactionDetails,
        *,
        idempotency_key: str | None = None,
    ) -> TransactionResult:
        return self.execute(
            "ledger.update_details",
            command,
            idempotency_key,
            TransactionResult,
            lambda: self._update_details(transaction_id, command),
        )

    def _update_details(
        self, transaction_id: uuid.UUID, command: UpdateTransactionDetails
    ) -> TransactionResult:
        tx: Transaction = self.get_owned(Transaction, transaction_id, lock=True)
        if tx.status == TransactionStatus.VOIDED or tx.kind == TransactionKind.REVERSAL:
            raise Conflict("عملیات ابطال‌شده قابل ویرایش نیست.", code="ALREADY_VOIDED")
        before = snapshot(tx, *TX_FIELDS, "description")
        fields = command.model_fields_set
        if "category_id" in fields:
            if (
                tx.kind not in (TransactionKind.INCOME, TransactionKind.EXPENSE)
                or command.category_id is None
            ):
                raise RuleViolation(
                    "دسته فقط برای درآمد و هزینه قابل تغییر است.", code="VALIDATION_ERROR"
                )
            kind = (
                CategoryKind.INCOME if tx.kind == TransactionKind.INCOME else CategoryKind.EXPENSE
            )
            self.category_of_kind(command.category_id, kind)
            tx.category_id = command.category_id
        if "description" in fields:
            tx.description = command.description
        self.session.flush()
        self.audit(
            "transaction.update_details",
            "transaction",
            tx.id,
            before=before,
            after=snapshot(tx, *TX_FIELDS, "description"),
        )
        return TransactionResult(transaction=transaction_view(self.session, tx))

    # -- reads
    def get_transaction(self, transaction_id: uuid.UUID) -> TransactionView:
        with self.read():
            return transaction_view(self.session, self.get_owned(Transaction, transaction_id))

    def list_transactions(
        self,
        *,
        kind: TransactionKind | None = None,
        account_id: uuid.UUID | None = None,
        category_id: uuid.UUID | None = None,
        party_id: uuid.UUID | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        search: str | None = None,
        include_voided: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> TransactionPage:
        with self.read():
            return self.list_transactions_in_read(
                kind=kind,
                account_id=account_id,
                category_id=category_id,
                party_id=party_id,
                date_from=date_from,
                date_to=date_to,
                search=search,
                include_voided=include_voided,
                page=page,
                page_size=page_size,
            )

    def list_transactions_in_read(
        self,
        *,
        kind: TransactionKind | None = None,
        account_id: uuid.UUID | None = None,
        category_id: uuid.UUID | None = None,
        party_id: uuid.UUID | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        search: str | None = None,
        include_voided: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> TransactionPage:
        """Same as `list_transactions` but for use *inside* an already open read transaction."""
        page_size = max(1, min(page_size, 100))
        page = max(1, page)
        conditions = [Transaction.user_id == self.user_id]
        if not include_voided:
            conditions += [
                Transaction.status == TransactionStatus.POSTED,
                Transaction.kind != TransactionKind.REVERSAL,
            ]
        if kind:
            conditions.append(Transaction.kind == kind)
        if category_id:
            conditions.append(Transaction.category_id == category_id)
        if party_id:
            conditions.append(Transaction.party_id == party_id)
        if date_from:
            conditions.append(Transaction.occurred_on >= date_from)
        if date_to:
            conditions.append(Transaction.occurred_on <= date_to)
        if search:
            # Header search (TopBar): match the description or the party name.
            like = f"%{search.strip()}%"
            conditions.append(
                or_(
                    Transaction.description.ilike(like),
                    Transaction.party_id.in_(
                        select(Party.id).where(
                            Party.user_id == self.user_id, Party.name.ilike(like)
                        )
                    ),
                )
            )
        if account_id:
            conditions.append(
                Transaction.id.in_(
                    select(LedgerEntry.transaction_id).where(
                        LedgerEntry.user_id == self.user_id,
                        LedgerEntry.account_id == account_id,
                    )
                )
            )
        total = self.session.execute(
            select(func.count()).select_from(Transaction).where(*conditions)
        ).scalar_one()
        rows = (
            self.session.execute(
                select(Transaction)
                .where(*conditions)
                .order_by(
                    Transaction.occurred_on.desc(),
                    Transaction.created_at.desc(),
                    Transaction.id,
                )
                .limit(page_size)
                .offset((page - 1) * page_size)
            )
            .scalars()
            .all()
        )
        return TransactionPage(
            items=[transaction_view(self.session, tx) for tx in rows],
            total=int(total),
            page=page,
            page_size=page_size,
        )
