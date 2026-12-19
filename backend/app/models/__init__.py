"""ORM models. Importing this package registers every table on `Base.metadata`
(required by Alembic autogenerate and the schema-drift test)."""

from app.db.base import Base
from app.models.assistant import AssistantOperation
from app.models.audit import AuditLog, IdempotencyKey
from app.models.auth import RefreshToken, UserSettings
from app.models.cheque import Cheque
from app.models.debt import Debt, DebtSettlement
from app.models.ledger import LedgerEntry, Transaction
from app.models.reference import Account, Category, Party
from app.models.reminder import JobRun, Notification, Reminder
from app.models.user import User

__all__ = [
    "Account",
    "AssistantOperation",
    "AuditLog",
    "Base",
    "Category",
    "Cheque",
    "Debt",
    "DebtSettlement",
    "IdempotencyKey",
    "JobRun",
    "LedgerEntry",
    "Notification",
    "Party",
    "RefreshToken",
    "Reminder",
    "Transaction",
    "User",
    "UserSettings",
]
