"""Assistant operation: a parsed-but-not-yet-executed command awaiting user confirmation.

The LLM is a suggester (docs/07 §7.1): every write intent is stored here as a
preview `payload` with a `payload_hash`, and only `confirm()` actually executes
it through the financial services. Rows expire after 10 minutes
(`ASSISTANT_OPERATION_TTL`) so a stale preview can never be confirmed later.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Text, UniqueConstraint, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.types import created_at_column, uuid_pk

ASSISTANT_OPERATION_TTL_SECONDS = 600  # 10 minutes (docs/07 §7.7)

STATUSES = (
    "awaiting_confirmation",
    "needs_clarification",
    "confirmed",
    "rejected",
    "executed",
    "expired",
    "failed",
    "unknown",
    "query",
)


class AssistantOperation(Base):
    __tablename__ = "assistant_operations"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        UniqueConstraint("user_id", "payload_hash"),
        Index("ix_assistant_ops_user_id_status", "user_id", "status"),
        Index("ix_assistant_ops_expires_at", "expires_at"),
        CheckConstraint(
            f"status IN ({','.join(repr(s) for s in STATUSES)})",
            name="ck_assistant_ops_status",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    intent: Mapped[str] = mapped_column(Text, nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    parsed_command: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    payload_hash: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'awaiting_confirmation'")
    )
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error_message: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
