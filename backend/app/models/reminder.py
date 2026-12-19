"""Reminder, notification and job-run tables (phase 6, docs/03 §3.3).

`Reminder` rows are created idempotently by the scheduler: the
UNIQUE(user_id, source_type, source_id, offset_days) constraint absorbs repeat
runs (ADR-0008). `Notification` is the in-app message the user reads — at most
one per reminder. `JobRun` records scheduler passes for observability; it has no
user_id (and no financial data), so it lives outside RLS.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.domain.enums import ReminderSource, ReminderStatus
from app.models.types import enum_type, uuid_pk


class Reminder(Base):
    __tablename__ = "reminders"
    __table_args__ = (
        UniqueConstraint("user_id", "source_type", "source_id", "offset_days"),
        Index(
            "ix_reminders_due",
            "remind_on",
            "status",
            postgresql_where=text("status = 'pending'"),
        ),
        Index("ix_reminders_user_id_source", "user_id", "source_type", "source_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    source_type: Mapped[ReminderSource] = mapped_column(
        enum_type(ReminderSource), nullable=False
    )
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    offset_days: Mapped[int] = mapped_column(Integer, nullable=False)
    remind_on: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[ReminderStatus] = mapped_column(
        enum_type(ReminderStatus), nullable=False, default=ReminderStatus.PENDING
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("reminder_id"),
        Index(
            "ix_notifications_unread",
            "user_id",
            "created_at",
            postgresql_where=text("read_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    reminder_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("reminders.id", ondelete="RESTRICT")
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class JobRun(Base):
    """One scheduler pass. `error_summary` never contains financial data."""

    __tablename__ = "job_runs"
    __table_args__ = (Index("ix_job_runs_job_name_started", "job_name", "started_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    job_name: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, nullable=False, default="running")
    processed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_summary: Mapped[str | None] = mapped_column(Text)
