import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.types import created_at_column, uuid_pk


class RefreshToken(Base):
    """One row per issued refresh token. Rotation creates a new row in the same `family_id`;
    reuse of an already-rotated token revokes the whole family (docs/adr/0006)."""

    __tablename__ = "refresh_tokens"
    __table_args__ = (
        ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        Index("ix_refresh_tokens_user_id_family_id", "user_id", "family_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    family_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    created_at: Mapped[datetime] = created_at_column()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user_agent: Mapped[str | None] = mapped_column(Text)


class UserSettings(Base):
    __tablename__ = "user_settings"
    __table_args__ = (
        ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        CheckConstraint("display_unit IN ('toman', 'rial')", name="display_unit"),
        CheckConstraint("cardinality(reminder_offsets) <= 5", name="reminder_offsets_size"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    display_unit: Mapped[str] = mapped_column(String(10), nullable=False, server_default="toman")
    reminder_offsets: Mapped[list[int]] = mapped_column(
        ARRAY(Integer), nullable=False, server_default=text("'{7,3,0}'")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
