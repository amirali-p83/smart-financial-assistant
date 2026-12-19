"""Domain enumerations. Values are stored as text in PostgreSQL (guarded by CHECK constraints)."""

from enum import StrEnum


class AccountType(StrEnum):
    CASH = "cash"
    BANK = "bank"
    POS = "pos"
    OTHER = "other"


class CategoryKind(StrEnum):
    INCOME = "income"
    EXPENSE = "expense"


class PartyType(StrEnum):
    PERSON = "person"
    COMPANY = "company"


class TransactionKind(StrEnum):
    INCOME = "income"
    EXPENSE = "expense"
    TRANSFER = "transfer"
    DEBT_PRINCIPAL = "debt_principal"
    DEBT_SETTLEMENT = "debt_settlement"
    CHEQUE_CLEARING = "cheque_clearing"
    REVERSAL = "reversal"


class TransactionStatus(StrEnum):
    POSTED = "posted"
    VOIDED = "voided"


class Source(StrEnum):
    UI = "ui"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class DebtDirection(StrEnum):
    PAYABLE = "payable"  # I owe
    RECEIVABLE = "receivable"  # I am owed


class DebtOrigin(StrEnum):
    LOAN = "loan"
    CREDIT_PURCHASE = "credit_purchase"
    CREDIT_SALE = "credit_sale"
    OTHER = "other"


class DebtStatus(StrEnum):
    OPEN = "open"
    PARTIAL = "partial"
    SETTLED = "settled"
    CANCELLED = "cancelled"


class ChequeDirection(StrEnum):
    RECEIVED = "received"
    ISSUED = "issued"


class ChequeStatus(StrEnum):
    PENDING = "pending"
    CLEARED = "cleared"
    BOUNCED = "bounced"
    CANCELLED = "cancelled"


class ReminderSource(StrEnum):
    CHEQUE = "cheque"
    DEBT = "debt"


class ReminderStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    CANCELLED = "cancelled"
