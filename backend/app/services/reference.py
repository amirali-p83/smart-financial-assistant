"""Accounts, categories and parties (the reference data every operation points at)."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.enums import CategoryKind, DebtDirection, DebtStatus, PartyType
from app.domain.errors import RuleViolation
from app.domain.money import MAX_AMOUNT_RIAL
from app.models import Account, Category, Debt, LedgerEntry, Party
from app.services.base import Context, ServiceBase, snapshot
from app.services.schemas import (
    AccountView,
    CategoryView,
    CreateAccount,
    CreateCategory,
    CreateParty,
    PartyDetail,
    PartyView,
    UpdateAccount,
    UpdateCategory,
    UpdateParty,
)

MAX_NAME_LENGTH = 120

DEFAULT_CATEGORIES: tuple[tuple[str, CategoryKind], ...] = (
    ("فروش", CategoryKind.INCOME),
    ("سایر درآمدها", CategoryKind.INCOME),
    ("خرید کالا", CategoryKind.EXPENSE),
    ("اجاره", CategoryKind.EXPENSE),
    ("حقوق و دستمزد", CategoryKind.EXPENSE),
    ("قبوض", CategoryKind.EXPENSE),
    ("حمل‌ونقل", CategoryKind.EXPENSE),
    ("تعمیر و نگهداری", CategoryKind.EXPENSE),
    ("سایر هزینه‌ها", CategoryKind.EXPENSE),
)


def clean_name(value: str, field_name: str = "name") -> str:
    name = " ".join(value.split())  # trims and collapses whitespace
    if not name or len(name) > MAX_NAME_LENGTH:
        raise RuleViolation(
            "نام باید بین ۱ تا ۱۲۰ نویسه باشد.",
            code="VALIDATION_ERROR",
            details=[{"field": field_name, "issue": "invalid_length"}],
        )
    return name


def seed_default_categories(session: Session, user_id: uuid.UUID) -> None:
    """Create the default categories for a new user (called by registration; no commit)."""
    for name, kind in DEFAULT_CATEGORIES:
        session.add(Category(user_id=user_id, name=name, kind=kind, is_system=True))
    session.flush()


def balances_by_account(session: Session, user_id: uuid.UUID) -> dict[uuid.UUID, int]:
    rows = session.execute(
        select(LedgerEntry.account_id, func.sum(LedgerEntry.amount_rial))
        .where(LedgerEntry.user_id == user_id)
        .group_by(LedgerEntry.account_id)
    ).all()
    return {account_id: int(total) for account_id, total in rows}


class ReferenceService(ServiceBase):
    def __init__(self, session: Session, ctx: Context) -> None:
        super().__init__(session, ctx)

    # ---------------------------------------------------------------- accounts
    def create_account(self, command: CreateAccount) -> AccountView:
        def operation() -> AccountView:
            opening = command.opening_balance_rial
            if not 0 <= opening <= MAX_AMOUNT_RIAL:
                raise RuleViolation(
                    "مانده اولیه خارج از محدوده مجاز است.",
                    code="AMOUNT_OUT_OF_RANGE",
                    details=[{"field": "opening_balance_rial", "issue": "out_of_range"}],
                )
            account = Account(
                user_id=self.user_id,
                name=clean_name(command.name),
                type=command.type,
                opening_balance_rial=opening,
            )
            self.session.add(account)
            self.session.flush()
            self.audit(
                "account.create",
                "account",
                account.id,
                after=snapshot(account, "id", "name", "type", "opening_balance_rial"),
            )
            return AccountView.model_validate(account).model_copy(update={"balance_rial": opening})

        return self.execute("reference.create_account", command, None, AccountView, operation)

    def list_accounts(self, *, include_archived: bool = False) -> list[AccountView]:
        with self.read():
            statement = select(Account).where(Account.user_id == self.user_id)
            if not include_archived:
                statement = statement.where(Account.is_archived.is_(False))
            accounts = self.session.execute(statement.order_by(Account.created_at, Account.name))
            balances = balances_by_account(self.session, self.user_id)
            return [
                AccountView.model_validate(a).model_copy(
                    update={"balance_rial": a.opening_balance_rial + balances.get(a.id, 0)}
                )
                for a in accounts.scalars()
            ]

    def get_account(self, account_id: uuid.UUID) -> AccountView:
        with self.read():
            account: Account = self.get_owned(Account, account_id)
            balance = balances_by_account(self.session, self.user_id).get(account.id, 0)
            return AccountView.model_validate(account).model_copy(
                update={"balance_rial": account.opening_balance_rial + balance}
            )

    def archive_account(self, account_id: uuid.UUID) -> AccountView:
        def operation() -> AccountView:
            account: Account = self.get_owned(Account, account_id, lock=True)
            account.is_archived = True
            self.audit("account.archive", "account", account.id)
            self.session.flush()
            balance = balances_by_account(self.session, self.user_id).get(account.id, 0)
            return AccountView.model_validate(account).model_copy(
                update={"balance_rial": account.opening_balance_rial + balance}
            )

        return self.execute("reference.archive_account", None, None, AccountView, operation)

    def update_account(self, account_id: uuid.UUID, command: UpdateAccount) -> AccountView:
        def operation() -> AccountView:
            account: Account = self.get_owned(Account, account_id, lock=True)
            before = snapshot(account, "name", "type")
            if "name" in command.model_fields_set and command.name is not None:
                account.name = clean_name(command.name)
            if "type" in command.model_fields_set and command.type is not None:
                account.type = command.type
            self.session.flush()
            self.audit(
                "account.update",
                "account",
                account.id,
                before=before,
                after=snapshot(account, "name", "type"),
            )
            balance = balances_by_account(self.session, self.user_id).get(account.id, 0)
            return AccountView.model_validate(account).model_copy(
                update={"balance_rial": account.opening_balance_rial + balance}
            )

        return self.execute("reference.update_account", command, None, AccountView, operation)

    # -------------------------------------------------------------- categories
    def update_category(self, category_id: uuid.UUID, command: UpdateCategory) -> CategoryView:
        def operation() -> CategoryView:
            category: Category = self.get_owned(Category, category_id, lock=True)
            if category.is_system:
                raise RuleViolation("دسته‌های پیش‌فرض قابل تغییر نام نیستند.", code="SYSTEM_CATEGORY")
            before = snapshot(category, "name")
            category.name = clean_name(command.name)
            self.session.flush()
            self.audit(
                "category.update",
                "category",
                category.id,
                before=before,
                after=snapshot(category, "name"),
            )
            return CategoryView.model_validate(category)

        return self.execute("reference.update_category", command, None, CategoryView, operation)

    def create_category(self, command: CreateCategory) -> CategoryView:
        def operation() -> CategoryView:
            category = Category(
                user_id=self.user_id, name=clean_name(command.name), kind=command.kind
            )
            self.session.add(category)
            self.session.flush()
            self.audit("category.create", "category", category.id)
            return CategoryView.model_validate(category)

        return self.execute("reference.create_category", command, None, CategoryView, operation)

    def list_categories(self, kind: CategoryKind | None = None) -> list[CategoryView]:
        with self.read():
            statement = select(Category).where(Category.user_id == self.user_id)
            if kind is not None:
                statement = statement.where(Category.kind == kind)
            rows = self.session.execute(statement.order_by(Category.kind, Category.name))
            return [CategoryView.model_validate(c) for c in rows.scalars()]

    # ----------------------------------------------------------------- parties
    def create_party(self, command: CreateParty) -> PartyView:
        def operation() -> PartyView:
            party = Party(
                user_id=self.user_id,
                name=clean_name(command.name),
                type=command.type,
                phone=command.phone,
                note=command.note,
            )
            self.session.add(party)
            self.session.flush()
            self.audit("party.create", "party", party.id)
            return PartyView.model_validate(party)

        return self.execute("reference.create_party", command, None, PartyView, operation)

    def list_parties(
        self, *, party_type: PartyType | None = None, include_archived: bool = False
    ) -> list[PartyView]:
        with self.read():
            statement = select(Party).where(Party.user_id == self.user_id)
            if party_type is not None:
                statement = statement.where(Party.type == party_type)
            if not include_archived:
                statement = statement.where(Party.is_archived.is_(False))
            rows = self.session.execute(statement.order_by(Party.name))
            return [PartyView.model_validate(p) for p in rows.scalars()]

    def get_party(self, party_id: uuid.UUID) -> PartyView:
        with self.read():
            return PartyView.model_validate(self.get_owned(Party, party_id))

    def update_party(self, party_id: uuid.UUID, command: UpdateParty) -> PartyView:
        def operation() -> PartyView:
            party: Party = self.get_owned(Party, party_id, lock=True)
            fields = command.model_fields_set
            before = snapshot(party, "name", "type", "phone", "note")
            if "name" in fields and command.name is not None:
                party.name = clean_name(command.name)
            if "type" in fields and command.type is not None:
                party.type = command.type
            if "phone" in fields:
                party.phone = command.phone
            if "note" in fields:
                party.note = command.note
            self.session.flush()
            self.audit(
                "party.update",
                "party",
                party.id,
                before=before,
                after=snapshot(party, "name", "type", "phone", "note"),
            )
            return PartyView.model_validate(party)

        return self.execute("reference.update_party", command, None, PartyView, operation)

    def get_party_detail(self, party_id: uuid.UUID) -> PartyDetail:
        with self.read():
            party: Party = self.get_owned(Party, party_id)
            rows = self.session.execute(
                select(
                    Debt.direction, func.sum(Debt.original_amount_rial - Debt.settled_amount_rial)
                )
                .where(
                    Debt.user_id == self.user_id,
                    Debt.party_id == party_id,
                    Debt.status.in_([DebtStatus.OPEN, DebtStatus.PARTIAL]),
                )
                .group_by(Debt.direction)
            ).all()
            owed = {direction: int(total) for direction, total in rows}
            return PartyDetail(
                **PartyView.model_validate(party).model_dump(),
                payable_remaining_rial=owed.get(DebtDirection.PAYABLE, 0),
                receivable_remaining_rial=owed.get(DebtDirection.RECEIVABLE, 0),
            )

    def archive_party(self, party_id: uuid.UUID) -> PartyView:
        def operation() -> PartyView:
            party: Party = self.get_owned(Party, party_id, lock=True)
            party.is_archived = True
            self.audit("party.archive", "party", party.id)
            self.session.flush()
            return PartyView.model_validate(party)

        return self.execute("reference.archive_party", None, None, PartyView, operation)
