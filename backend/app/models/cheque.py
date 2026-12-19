import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.domain.enums import ChequeDirection, ChequeStatus
from app.models.types import created_at_column, enum_type, uuid_pk


class Cheque(Base):
    __tablename__ = "cheques"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        UniqueConstraint("user_id", "direction", "bank_name", "cheque_number"),
        UniqueConstraint("clearing_transaction_id"),
        ForeignKeyConstraint(["user_id", "party_id"], ["parties.user_id", "parties.id"]),
        ForeignKeyConstraint(["user_id", "debt_id"], ["debts.user_id", "debts.id"]),
        ForeignKeyConstraint(["user_id", "category_id"], ["categories.user_id", "categories.id"]),
        ForeignKeyConstraint(["user_id", "account_id"], ["accounts.user_id", "accounts.id"]),
        ForeignKeyConstraint(
            ["user_id", "clearing_transaction_id"], ["transactions.user_id", "transactions.id"]
        ),
        Index("ix_cheques_user_id_status_due_date", "user_id", "status", "due_date"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    party_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    direction: Mapped[ChequeDirection] = mapped_column(enum_type(ChequeDirection), nullable=False)
    cheque_number: Mapped[str] = mapped_column(Text, nullable=False)
    bank_name: Mapped[str] = mapped_column(Text, nullable=False)
    amount_rial: Mapped[int] = mapped_column(BigInteger, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[ChequeStatus] = mapped_column(
        enum_type(ChequeStatus), nullable=False, default=ChequeStatus.PENDING
    )
    debt_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    category_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    account_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    clearing_transaction_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    cleared_on: Mapped[date | None] = mapped_column(Date)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
