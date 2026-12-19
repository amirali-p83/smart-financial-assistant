"""Commands (inputs) and views/results (outputs) of the financial services.

Amounts are `StrictInt` rials: floats, numeric strings and bools are rejected (R-01).
Results are pydantic models so that an idempotent replay can return the stored result.
"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictInt

from app.domain.enums import (
    AccountType,
    CategoryKind,
    ChequeDirection,
    ChequeStatus,
    DebtDirection,
    DebtOrigin,
    DebtStatus,
    PartyType,
    Source,
    TransactionKind,
    TransactionStatus,
)


class Command(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class View(BaseModel):
    model_config = ConfigDict(frozen=True, from_attributes=True)


# ------------------------------------------------------------------ reference data
class CreateAccount(Command):
    name: str
    type: AccountType
    opening_balance_rial: StrictInt = 0


class CreateCategory(Command):
    name: str
    kind: CategoryKind


class CreateParty(Command):
    name: str
    type: PartyType
    phone: str | None = None
    note: str | None = None


class UpdateAccount(Command):
    """Partial update: only the fields that are present are changed."""

    name: str | None = None
    type: AccountType | None = None


class UpdateCategory(Command):
    name: str


class UpdateParty(Command):
    """Partial update. `phone`/`note` may be set to null explicitly to clear them."""

    name: str | None = None
    type: PartyType | None = None
    phone: str | None = None
    note: str | None = None


class AccountView(View):
    id: uuid.UUID
    name: str
    type: AccountType
    opening_balance_rial: int
    is_archived: bool
    balance_rial: int | None = None


class CategoryView(View):
    id: uuid.UUID
    name: str
    kind: CategoryKind
    is_system: bool


class PartyView(View):
    id: uuid.UUID
    name: str
    type: PartyType
    phone: str | None
    note: str | None
    is_archived: bool


class PartyDetail(PartyView):
    """A party with what is currently owed to/by it (open and partially settled debts)."""

    payable_remaining_rial: int = 0  # I owe this party
    receivable_remaining_rial: int = 0  # this party owes me


# ------------------------------------------------------------------ transactions
class CreateTransaction(Command):
    """Income or expense on one account."""

    kind: Literal[TransactionKind.INCOME, TransactionKind.EXPENSE]
    amount_rial: StrictInt
    account_id: uuid.UUID
    category_id: uuid.UUID
    occurred_on: date
    party_id: uuid.UUID | None = None
    description: str | None = None


class CreateTransfer(Command):
    from_account_id: uuid.UUID
    to_account_id: uuid.UUID
    amount_rial: StrictInt
    occurred_on: date
    description: str | None = None


class UpdateTransactionDetails(Command):
    """Only the fields that are explicitly set are changed."""

    description: str | None = None
    category_id: uuid.UUID | None = None


class EntryView(View):
    account_id: uuid.UUID
    amount_rial: int


class TransactionView(View):
    id: uuid.UUID
    kind: TransactionKind
    amount_rial: int
    occurred_on: date
    occurred_on_jalali: str
    description: str | None
    category_id: uuid.UUID | None
    party_id: uuid.UUID | None
    status: TransactionStatus
    reverses_transaction_id: uuid.UUID | None
    source: Source
    created_at: datetime
    entries: list[EntryView]


class TransactionResult(View):
    transaction: TransactionView
    reversal: TransactionView | None = None
    negative_balance_warning: bool = False


class TransactionPage(View):
    items: list[TransactionView]
    total: int
    page: int
    page_size: int


# ------------------------------------------------------------------ debts
class CreateDebt(Command):
    party_id: uuid.UUID
    direction: DebtDirection
    amount_rial: StrictInt
    issued_on: date
    due_date: date | None = None
    origin: DebtOrigin = DebtOrigin.OTHER
    description: str | None = None
    category_id: uuid.UUID | None = None
    recognize_in_pnl: bool = False
    principal_account_id: uuid.UUID | None = None  # loans only: where the money was received/paid


class SettleDebt(Command):
    amount_rial: StrictInt
    account_id: uuid.UUID
    paid_on: date
    note: str | None = None


class DebtView(View):
    id: uuid.UUID
    party_id: uuid.UUID
    direction: DebtDirection
    original_amount_rial: int
    settled_amount_rial: int
    remaining_rial: int
    issued_on: date
    due_date: date | None
    origin: DebtOrigin
    recognize_in_pnl: bool
    category_id: uuid.UUID | None
    description: str | None
    principal_transaction_id: uuid.UUID | None
    status: DebtStatus


class SettlementView(View):
    id: uuid.UUID
    debt_id: uuid.UUID
    account_id: uuid.UUID
    transaction_id: uuid.UUID
    amount_rial: int
    paid_on: date
    note: str | None
    voided: bool


class DebtDetail(View):
    debt: DebtView
    settlements: list[SettlementView]


class DebtResult(View):
    debt: DebtView
    settlement: SettlementView | None = None
    transaction: TransactionView | None = None
    negative_balance_warning: bool = False


# ------------------------------------------------------------------ cheques
class CreateCheque(Command):
    direction: ChequeDirection
    party_id: uuid.UUID
    cheque_number: str
    bank_name: str
    amount_rial: StrictInt
    due_date: date
    debt_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    account_id: uuid.UUID | None = None
    description: str | None = None


class ClearCheque(Command):
    cleared_on: date
    account_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None  # only for a cheque that has no debt/category yet


class ChequeView(View):
    id: uuid.UUID
    party_id: uuid.UUID
    direction: ChequeDirection
    cheque_number: str
    bank_name: str
    amount_rial: int
    due_date: date
    status: ChequeStatus
    debt_id: uuid.UUID | None
    category_id: uuid.UUID | None
    account_id: uuid.UUID | None
    clearing_transaction_id: uuid.UUID | None
    cleared_on: date | None
    description: str | None


class ChequeResult(View):
    cheque: ChequeView
    transaction: TransactionView | None = None
    debt: DebtView | None = None
    negative_balance_warning: bool = False


# ------------------------------------------------------------------ reports (read-only)
class CategoryTotal(View):
    category_id: uuid.UUID
    category_name: str
    amount_rial: int


class ProfitLossReport(View):
    """R-15: only explicitly recorded income/expense; never derived from the cash difference."""

    start: date
    end: date
    income_rial: int
    expense_rial: int
    profit_rial: int
    income_by_category: list[CategoryTotal]
    expense_by_category: list[CategoryTotal]


class CashFlowReport(View):
    """Money that actually moved through accounts (transfers between own accounts excluded)."""

    start: date
    end: date
    inflow_rial: int
    outflow_rial: int
    net_rial: int


class UpcomingItem(View):
    source: Literal["cheque", "debt"]
    id: uuid.UUID
    party_id: uuid.UUID
    due_date: date | None
    amount_rial: int


class UpcomingReport(View):
    """R-14: obligations (payable) or expected inflows (receivable) without double counting."""

    direction: DebtDirection
    until: date
    items: list[UpcomingItem]
    total_rial: int  # items with a due date on or before `until` (overdue included)
    undated_total_rial: int  # debts without a due date (not part of total_rial)


class DueTodayItem(View):
    """One due-or-overdue item the user must be asked about on app open."""

    source: Literal["cheque", "debt"]
    id: uuid.UUID
    party_id: uuid.UUID
    amount_rial: int
    due_date: date | None
    description: str | None = None
    bank_name: str | None = None  # cheques only


class DueTodayReport(View):
    """FR-09 (v0.7.2.5): pending ISSUED cheques and open PAYABLE debts whose
    due date is today or past. The frontend shows one "پرداخت شد؟" dialog per
    item; "پرداخت" clears the cheque / settles the debt (money leaves the
    account), "پرداخت نشد" bounces the cheque (+ warning notification)."""

    today: date
    items: list[DueTodayItem]
    total_rial: int


class MonthlySummary(View):
    jalali_year: int
    jalali_month: int
    start: date
    end: date
    income_rial: int
    expense_rial: int
    profit_rial: int
    net_cash_flow_rial: int
    income_change_percent: int | None
    expense_change_percent: int | None


class IncomeExpensePoint(View):
    jalali_year: int
    jalali_month: int
    start: date
    end: date
    income_rial: int
    expense_rial: int


class UpcomingChequeView(View):
    cheque: ChequeView
    days_until: int  # negative = overdue


class DashboardView(View):
    today: date
    today_jalali: str
    total_balance_rial: int
    jalali_year: int
    jalali_month: int
    month_income_rial: int
    month_expense_rial: int
    income_change_percent: int | None
    expense_change_percent: int | None
    payable_remaining_rial: int
    receivable_remaining_rial: int
    upcoming_cheques: list[UpcomingChequeView]
    debts: list[DebtView]
    recent_transactions: list[TransactionView]
