import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.domain.enums import Source, TransactionKind, TransactionStatus
from app.models.types import created_at_column, enum_type, uuid_pk


class Transaction(Base):
    """Header of a cash event (immutable except status/void info, description, category, party)."""

    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        UniqueConstraint("reverses_transaction_id"),
        ForeignKeyConstraint(["user_id", "category_id"], ["categories.user_id", "categories.id"]),
        ForeignKeyConstraint(["user_id", "party_id"], ["parties.user_id", "parties.id"]),
        ForeignKeyConstraint(
            ["user_id", "reverses_transaction_id"],
            ["transactions.user_id", "transactions.id"],
        ),
        Index("ix_transactions_user_id_occurred_on", "user_id", "occurred_on"),
        Index("ix_transactions_user_id_kind_occurred_on", "user_id", "kind", "occurred_on"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    kind: Mapped[TransactionKind] = mapped_column(enum_type(TransactionKind), nullable=False)
    amount_rial: Mapped[int] = mapped_column(BigInteger, nullable=False)
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    category_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    party_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    status: Mapped[TransactionStatus] = mapped_column(
        enum_type(TransactionStatus), nullable=False, default=TransactionStatus.POSTED
    )
    reverses_transaction_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    source: Mapped[Source] = mapped_column(enum_type(Source), nullable=False)
    created_at: Mapped[datetime] = created_at_column()
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(Text)


class LedgerEntry(Base):
    """Signed change of one account's balance. Rows are never updated or deleted."""

    __tablename__ = "ledger_entries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "transaction_id"], ["transactions.user_id", "transactions.id"]
        ),
        ForeignKeyConstraint(["user_id", "account_id"], ["accounts.user_id", "accounts.id"]),
        Index("ix_ledger_entries_user_id_account_id", "user_id", "account_id"),
        Index("ix_ledger_entries_transaction_id", "transaction_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    transaction_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    account_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    amount_rial: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = created_at_column()
