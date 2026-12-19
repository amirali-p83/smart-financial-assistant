import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.domain.enums import DebtDirection, DebtOrigin, DebtStatus
from app.models.types import created_at_column, enum_type, uuid_pk


class Debt(Base):
    __tablename__ = "debts"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        UniqueConstraint("principal_transaction_id"),
        ForeignKeyConstraint(["user_id", "party_id"], ["parties.user_id", "parties.id"]),
        ForeignKeyConstraint(["user_id", "category_id"], ["categories.user_id", "categories.id"]),
        ForeignKeyConstraint(
            ["user_id", "principal_transaction_id"], ["transactions.user_id", "transactions.id"]
        ),
        Index("ix_debts_user_id_status_due_date", "user_id", "status", "due_date"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    party_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    direction: Mapped[DebtDirection] = mapped_column(enum_type(DebtDirection), nullable=False)
    original_amount_rial: Mapped[int] = mapped_column(BigInteger, nullable=False)
    settled_amount_rial: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    issued_on: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date)
    origin: Mapped[DebtOrigin] = mapped_column(enum_type(DebtOrigin), nullable=False)
    recognize_in_pnl: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    description: Mapped[str | None] = mapped_column(Text)
    principal_transaction_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    status: Mapped[DebtStatus] = mapped_column(
        enum_type(DebtStatus), nullable=False, default=DebtStatus.OPEN
    )
    created_at: Mapped[datetime] = created_at_column()


class DebtSettlement(Base):
    __tablename__ = "debt_settlements"
    __table_args__ = (
        UniqueConstraint("transaction_id"),
        ForeignKeyConstraint(["user_id", "debt_id"], ["debts.user_id", "debts.id"]),
        ForeignKeyConstraint(["user_id", "account_id"], ["accounts.user_id", "accounts.id"]),
        ForeignKeyConstraint(
            ["user_id", "transaction_id"], ["transactions.user_id", "transactions.id"]
        ),
        Index("ix_debt_settlements_debt_id", "debt_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    debt_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    account_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    transaction_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    amount_rial: Mapped[int] = mapped_column(BigInteger, nullable=False)
    paid_on: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()
