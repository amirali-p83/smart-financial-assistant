"""Test helpers: an `Actor` is one user with its own database session and all services."""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy.orm import Session, sessionmaker

from app.domain.enums import AccountType, CategoryKind, PartyType, TransactionKind
from app.models import User
from app.services.base import Context
from app.services.cheques import ChequeService
from app.services.debts import DebtService
from app.services.ledger import LedgerService
from app.services.reference import ReferenceService
from app.services.reports import ReportService
from app.services.schemas import (
    CreateAccount,
    CreateCategory,
    CreateParty,
    CreateTransaction,
    TransactionResult,
)

# "Now" is fixed so that date rules are deterministic: Tehran date is 2026-10-26.
FIXED_NOW = datetime(2026, 10, 26, 9, 0, tzinfo=UTC)
TODAY = date(2026, 10, 26)
D = date(2026, 10, 20)  # a convenient date in the past

TOMAN = 10  # 1 toman = 10 rial; tests write amounts as `n * TOMAN`


class Actor:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        user_id: uuid.UUID | None = None,
    ) -> None:
        self._factory = session_factory
        self.session = session_factory()
        if user_id is None:
            user = User(email=f"{uuid.uuid4().hex[:12]}@test.example", password_hash="x")
            self.session.add(user)
            self.session.commit()
            user_id = user.id
        self.user_id = user_id
        self.ctx = Context(user_id=user_id, clock=lambda: FIXED_NOW, request_id="test-request")
        self.ref = ReferenceService(self.session, self.ctx)
        self.ledger = LedgerService(self.session, self.ctx)
        self.debts = DebtService(self.session, self.ctx)
        self.cheques = ChequeService(self.session, self.ctx)
        self.reports = ReportService(self.session, self.ctx)

    def clone(self) -> "Actor":
        """Same user, brand-new session (to simulate concurrent requests)."""
        return Actor(self._factory, self.user_id)

    def close(self) -> None:
        self.session.close()

    # ------------------------------------------------------------ builders
    def account(
        self, name: str | None = None, opening: int = 0, type_: AccountType = AccountType.CASH
    ) -> uuid.UUID:
        view = self.ref.create_account(
            CreateAccount(
                name=name or f"حساب {uuid.uuid4().hex[:6]}",
                type=type_,
                opening_balance_rial=opening,
            )
        )
        return view.id

    def category(self, kind: CategoryKind, name: str | None = None) -> uuid.UUID:
        return self.ref.create_category(
            CreateCategory(name=name or f"دسته {uuid.uuid4().hex[:6]}", kind=kind)
        ).id

    def party(self, name: str | None = None, type_: PartyType = PartyType.COMPANY) -> uuid.UUID:
        return self.ref.create_party(
            CreateParty(name=name or f"شخص {uuid.uuid4().hex[:6]}", type=type_)
        ).id

    def balance(self, account_id: uuid.UUID) -> int:
        return self.ref.get_account(account_id).balance_rial or 0

    def total_balance(self) -> int:
        return sum(a.balance_rial or 0 for a in self.ref.list_accounts(include_archived=True))

    def income(
        self,
        amount: int,
        account: uuid.UUID,
        *,
        on: date = D,
        category: uuid.UUID | None = None,
        key: str | None = None,
    ) -> TransactionResult:
        category = category or self.category(CategoryKind.INCOME)
        return self.ledger.create_transaction(
            CreateTransaction(
                kind=TransactionKind.INCOME,
                amount_rial=amount,
                account_id=account,
                category_id=category,
                occurred_on=on,
            ),
            idempotency_key=key,
        )

    def expense(
        self,
        amount: int,
        account: uuid.UUID,
        *,
        on: date = D,
        category: uuid.UUID | None = None,
        key: str | None = None,
    ) -> TransactionResult:
        category = category or self.category(CategoryKind.EXPENSE)
        return self.ledger.create_transaction(
            CreateTransaction(
                kind=TransactionKind.EXPENSE,
                amount_rial=amount,
                account_id=account,
                category_id=category,
                occurred_on=on,
            ),
            idempotency_key=key,
        )
