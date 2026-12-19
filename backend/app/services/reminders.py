"""Reminder scheduling and in-app notifications (phase 6, FR-09).

Two layers:

* `ReminderService` — user-facing reads (list reminders, dismiss; list
  notifications, mark read). Runs under the requester's RLS context like every
  other service.
* `ReminderEngine` — the system side. `schedule_all()` scans every user's open
  cheques/debts and creates the missing `Reminder` rows from that user's
  `reminder_offsets`; `send_due()` turns due reminders into `Notification` rows.
  Both run in the Celery worker, one user per transaction with `app.user_id`
  set for that user (RLS applies per row), and both are idempotent:
  UNIQUE(user_id, source_type, source_id, offset_days) absorbs repeat
  scheduling runs and UNIQUE(notifications.reminder_id) makes a retried send a
  no-op (ADR-0008).
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import cast

from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from app.domain.enums import (
    ChequeDirection,
    ChequeStatus,
    DebtDirection,
    DebtStatus,
    ReminderSource,
    ReminderStatus,
)
from app.domain.jalali import format_jalali, tehran_today
from app.models import (
    Account,
    Cheque,
    Debt,
    JobRun,
    Notification,
    Party,
    Reminder,
    User,
    UserSettings,
)
from app.services.base import ServiceBase

logger = logging.getLogger("app.reminders")

# A source is scheduled only if its due date is within this window, so rows do
# not accumulate for sources that will never be due within a year.
SCHEDULE_HORIZON_DAYS = 366

DEFAULT_OFFSETS = [7, 3, 0]  # matches user_settings.reminder_offsets server default

CHEQUE_TITLE = "سررسید چک"
DEBT_TITLES = {
    DebtDirection.PAYABLE: "سررسید بدهی",
    DebtDirection.RECEIVABLE: "سررسید طلب",
}
DEBT_BODY_VERBS = {
    DebtDirection.PAYABLE: "بدهی به",
    DebtDirection.RECEIVABLE: "طلب از",
}


@dataclass(frozen=True)
class EngineStats:
    """One scheduler/send pass summary (goes into job_runs, no financial data)."""

    users: int = 0
    scheduled: int = 0  # new pending rows created
    sent: int = 0
    failed: int = 0  # per-user/per-reminder failures that did not stop the pass


class ReminderView(BaseModel):
    id: uuid.UUID
    source_type: ReminderSource
    source_id: uuid.UUID
    offset_days: int
    remind_on: date
    status: ReminderStatus
    sent_at: datetime | None = None


class NotificationView(BaseModel):
    id: uuid.UUID
    title: str
    body: str
    read_at: datetime | None = None
    created_at: datetime


class UnreadCountView(BaseModel):
    unread: int


def _set_rls_user(session: Session, user_id: uuid.UUID) -> None:
    """Point RLS at one user for this connection (system actor, per-user scope)."""
    session.execute(text("SELECT set_config('app.user_id', :uid, false)"), {"uid": str(user_id)})


class ReminderService(ServiceBase):
    """User-facing reminder/notification reads and dismissals."""

    # ------------------------------------------------------------- reminders
    def list_reminders(self) -> list[ReminderView]:
        """Pending + sent reminders of the current user, soonest first.

        Filters on user_id explicitly (like every other service) so isolation
        also holds when RLS is bypassed by a superuser role (dev compose, tests).
        """
        with self.read():
            rows = self.session.execute(
                select(Reminder)
                .where(
                    Reminder.user_id == self.user_id,
                    Reminder.status.in_((ReminderStatus.PENDING, ReminderStatus.SENT)),
                )
                .order_by(Reminder.remind_on, Reminder.id)
                .limit(200)
            ).scalars()
            return [self._view(r) for r in rows]

    def dismiss(self, reminder_id: uuid.UUID) -> ReminderView:
        """Cancel a pending reminder so it never notifies."""

        def operation() -> ReminderView:
            reminder = self.get_owned(Reminder, reminder_id)
            if reminder.status == ReminderStatus.PENDING:
                reminder.status = ReminderStatus.CANCELLED
                reminder.dismissed_at = self.now()
                self.session.flush()
            return self._view(reminder)

        return self.execute("reminders.dismiss", None, None, ReminderView, operation)

    # --------------------------------------------------------- notifications
    def list_notifications(
        self, unread_only: bool = False, limit: int = 50
    ) -> list[NotificationView]:
        with self.read():
            stmt = (
                select(Notification)
                .where(Notification.user_id == self.user_id)
                .order_by(Notification.created_at.desc())
                .limit(limit)
            )
            if unread_only:
                stmt = stmt.where(Notification.read_at.is_(None))
            return [
                NotificationView(
                    id=n.id,
                    title=n.title,
                    body=n.body,
                    read_at=n.read_at,
                    created_at=n.created_at,
                )
                for n in self.session.execute(stmt).scalars()
            ]

    def mark_read(self, notification_id: uuid.UUID) -> NotificationView:
        def operation() -> NotificationView:
            n = self.get_owned(Notification, notification_id)
            if n.read_at is None:
                n.read_at = self.now()
                self.session.flush()
            return NotificationView(
                id=n.id, title=n.title, body=n.body, read_at=n.read_at, created_at=n.created_at
            )

        return self.execute("notifications.read", None, None, NotificationView, operation)

    def mark_all_read(self) -> UnreadCountView:
        def operation() -> UnreadCountView:
            rows = (
                self.session.execute(
                    select(Notification).where(
                        Notification.user_id == self.user_id, Notification.read_at.is_(None)
                    )
                )
                .scalars()
                .all()
            )
            for n in rows:
                n.read_at = self.now()
            self.session.flush()
            return UnreadCountView(unread=0)

        return self.execute("notifications.read_all", None, None, UnreadCountView, operation)

    def unread_count(self) -> int:
        with self.read():
            return int(
                self.session.execute(
                    select(func.count())
                    .select_from(Notification)
                    .where(Notification.user_id == self.user_id, Notification.read_at.is_(None))
                ).scalar_one()
            )

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _view(r: Reminder) -> ReminderView:
        return ReminderView(
            id=r.id,
            source_type=r.source_type,
            source_id=r.source_id,
            offset_days=r.offset_days,
            remind_on=r.remind_on,
            status=r.status,
            sent_at=r.sent_at,
        )


class ReminderEngine:
    """System-side scheduler; instantiated per run by the Celery task (or tests)."""

    def __init__(
        self, session_factory: sessionmaker[Session], clock: Callable[[], datetime]
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock

    # ------------------------------------------------------------- scheduling
    def schedule_all(self, today: date | None = None) -> EngineStats:
        """(Re)create the missing pending reminders for every user. Idempotent."""
        stats = EngineStats()
        job_id = self._start_job("reminder.schedule")
        run_day = today or tehran_today(self._clock())
        with self._session_factory() as session:
            user_ids = list(session.execute(select(User.id)).scalars())
        for user_id in user_ids:
            try:
                created = self._schedule_user(user_id, run_day)
                stats = replace(stats, users=stats.users + 1, scheduled=stats.scheduled + created)
            except Exception as exc:
                logger.warning("reminder_schedule_user_failed user=%s: %s", user_id, exc)
                stats = replace(stats, failed=stats.failed + 1)
        self._finish_job(job_id, stats.scheduled, stats.failed)
        return stats

    def _schedule_user(self, user_id: uuid.UUID, today: date) -> int:
        """Create the missing reminder rows for one user; returns rows created.

        A reminder whose `remind_on` would already be in the past (a source
        registered close to its due date) is not created at all — the user
        learns about that due date from the item itself, and a burst of
        "7/3 days left" notifications for a cheque due tomorrow is noise.
        `remind_on == today` is kept so offset 0 fires on the due day itself.
        """
        horizon = date.fromordinal(today.toordinal() + SCHEDULE_HORIZON_DAYS)
        with self._session_factory() as session:
            _set_rls_user(session, user_id)
            offsets = (
                session.execute(
                    select(UserSettings.reminder_offsets).where(UserSettings.user_id == user_id)
                ).scalar_one_or_none()
                or DEFAULT_OFFSETS
            )
            before = self._pending_count(session, user_id)

            targets: list[tuple[ReminderSource, uuid.UUID, date]] = [
                *(
                    (ReminderSource.CHEQUE, c.id, c.due_date)
                    for c in session.execute(
                        select(Cheque).where(
                            Cheque.user_id == user_id,
                            Cheque.status == ChequeStatus.PENDING,
                            Cheque.due_date <= horizon,
                        )
                    ).scalars()
                ),
                *(
                    (ReminderSource.DEBT, d.id, due)
                    for d in session.execute(
                        select(Debt).where(
                            Debt.user_id == user_id,
                            Debt.status.in_((DebtStatus.OPEN, DebtStatus.PARTIAL)),
                            Debt.due_date.is_not(None),
                            Debt.due_date <= horizon,
                        )
                    ).scalars()
                    # narrowed by the is_not(None) filter above
                    for due in [cast("date", d.due_date)]
                ),
            ]

            for source_type, source_id, due_date in targets:
                for offset in offsets:
                    remind_on = date.fromordinal(due_date.toordinal() - offset)
                    if remind_on < today:
                        continue  # that moment has passed; only future ones remain useful
                    session.execute(
                        pg_insert(Reminder)
                        .values(
                            user_id=user_id,
                            source_type=source_type,
                            source_id=source_id,
                            offset_days=offset,
                            remind_on=remind_on,
                            status=ReminderStatus.PENDING,
                        )
                        .on_conflict_do_nothing(
                            constraint="uq_reminders_user_id_source_type_source_id_offset_days"
                        )
                    )
            created = self._pending_count(session, user_id) - before
            session.commit()
        return created

    @staticmethod
    def _pending_count(session: Session, user_id: uuid.UUID) -> int:
        """Pending reminder rows of one user (rowcount after ON CONFLICT is unreliable)."""
        return int(
            session.execute(
                select(func.count())
                .select_from(Reminder)
                .where(Reminder.user_id == user_id, Reminder.status == ReminderStatus.PENDING)
            ).scalar_one()
        )

    # ------------------------------------------------------------- sending
    def send_due(self, today: date | None = None) -> EngineStats:
        """Turn due pending reminders into notifications. Idempotent per UNIQUE."""
        stats = EngineStats()
        job_id = self._start_job("reminder.send")
        run_day = today or tehran_today(self._clock())
        with self._session_factory() as session:
            due_ids = list(
                session.execute(
                    select(Reminder.id).where(
                        Reminder.status == ReminderStatus.PENDING,
                        Reminder.remind_on <= run_day,
                    )
                ).scalars()
            )
        for reminder_id in due_ids:
            try:
                if self._send_one(reminder_id):
                    stats = replace(stats, sent=stats.sent + 1)
            except Exception as exc:
                logger.warning("reminder_send_failed id=%s: %s", reminder_id, exc)
                stats = replace(stats, failed=stats.failed + 1)
        self._finish_job(job_id, stats.sent, stats.failed)
        # FR-09: also check bounced cheques against the current balance.
        try:
            self.notify_bounced_cheque_funds()
        except Exception as exc:
            logger.warning("bounced_funds_check_failed: %s", exc)
        return stats

    def notify_bounced_cheque_funds(self) -> int:
        """FR-09 (v0.7.2.5): one notification per bounced cheque whose amount
        the user can now pay.

        Runs in every periodic pass: for each user's BOUNCED issued cheques,
        when the sum of their account balances first reaches the cheque
        amount, post «موجودی برای پرداخت چک برگشتی کافی است». Sent once per
        cheque (marker in the body), never repeated afterwards.
        """
        sent = 0
        with self._session_factory() as session:
            user_ids = list(session.execute(select(User.id)).scalars())
        for user_id in user_ids:
            try:
                with self._session_factory() as session:
                    _set_rls_user(session, user_id)
                    balance = int(
                        session.execute(
                            select(func.coalesce(func.sum(Account.balance_rial), 0)).where(
                                Account.user_id == user_id, Account.is_archived.is_(False)
                            )
                        ).scalar_one()
                        or 0
                    )
                    bounced = list(
                        session.execute(
                            select(Cheque).where(
                                Cheque.user_id == user_id,
                                Cheque.status == ChequeStatus.BOUNCED,
                                Cheque.direction == ChequeDirection.ISSUED,
                            )
                        ).scalars()
                    )
                    for cheque in bounced:
                        if balance < cheque.amount_rial:
                            continue
                        # already notified for this cheque? (marker in body)
                        already = session.execute(
                            select(func.count())
                            .select_from(Notification)
                            .where(
                                Notification.user_id == user_id,
                                Notification.reminder_id.is_(None),
                                Notification.body.like(f"%{_FUNDS_MARKER}%"),
                                Notification.body.like(f"%{cheque.id}%"),
                            )
                        ).scalar_one()
                        if already:
                            continue
                        who = _party_name(session, cheque.party_id)
                        session.add(
                            Notification(
                                user_id=user_id,
                                reminder_id=None,
                                title="موجودی کافی برای چک برگشتی",
                                body=(
                                    f"موجودی حساب‌های شما هم‌اکنون برای پرداخت چک برگشتی "
                                    f"«{who}» به مبلغ {cheque.amount_rial // 10:,} تومان کافی است؛"
                                    f" آن را پرداخت کنید. [{_FUNDS_MARKER} {cheque.id}]"
                                ),
                            )
                        )
                        sent += 1
                    session.commit()
            except Exception as exc:  # one user must not stop the rest
                logger.warning("bounced_funds_notify_failed user=%s: %s", user_id, exc)
        if sent:
            logger.info("bounced_cheque_funds_notifications=%d", sent)
        return sent

    def _send_one(self, reminder_id: uuid.UUID) -> bool:
        """Render + insert the notification and mark the reminder sent."""
        with self._session_factory() as session:
            reminder = session.get(Reminder, reminder_id)
            if reminder is None or reminder.status != ReminderStatus.PENDING:
                return False  # dismissed/cancelled meanwhile
            _set_rls_user(session, reminder.user_id)
            title, body = _render_message(session, reminder)
            session.execute(
                pg_insert(Notification)
                .values(user_id=reminder.user_id, reminder_id=reminder.id, title=title, body=body)
                .on_conflict_do_nothing(constraint="uq_notifications_reminder_id")
            )
            reminder.status = ReminderStatus.SENT
            reminder.sent_at = self._clock()
            session.commit()
            return True

    # ------------------------------------------------------------- job runs
    def _start_job(self, name: str) -> uuid.UUID | None:
        try:
            with self._session_factory() as session:
                job = JobRun(job_name=name, status="running")
                session.add(job)
                session.commit()
                return job.id
        except Exception as exc:
            logger.warning("job_run_create_failed name=%s: %s", name, exc)
            return None

    def _finish_job(self, job_id: uuid.UUID | None, processed: int, failures: int = 0) -> None:
        if job_id is None:
            return
        try:
            with self._session_factory() as session:
                job = session.get(JobRun, job_id)
                if job is not None:
                    job.status = "failed" if failures else "success"
                    job.finished_at = datetime.now(UTC)
                    job.processed_count = processed
                    session.commit()
        except Exception as exc:
            logger.warning("job_run_finish_failed id=%s: %s", job_id, exc)


def _party_name(session: Session, party_id: uuid.UUID | None) -> str:
    """Party display name, with a neutral fallback if the row is gone."""
    if party_id is None:
        return "طرف حساب"
    party = session.get(Party, party_id)
    return party.name if party is not None else "طرف حساب"


def _render_message(session: Session, reminder: Reminder) -> tuple[str, str]:
    """Human-readable Persian message for one reminder (amounts stay out of titles)."""
    if reminder.source_type == ReminderSource.CHEQUE:
        cheque = session.get(Cheque, reminder.source_id)
        who = _party_name(session, cheque.party_id if cheque else None)
        due_on = cheque.due_date if cheque else reminder.remind_on
        title = f"{CHEQUE_TITLE} — {who}"
        body = _due_body(f"چک {who}", due_on, reminder.offset_days)
        return title, body

    debt = session.get(Debt, reminder.source_id)
    who = _party_name(session, debt.party_id if debt else None)
    direction = debt.direction if debt else DebtDirection.PAYABLE
    title = f"{DEBT_TITLES[direction]} — {who}"
    subject = f"{DEBT_BODY_VERBS[direction]} {who}"
    due_on = debt.due_date if debt and debt.due_date else reminder.remind_on
    body = _due_body(subject, due_on, reminder.offset_days)
    return title, body


def _due_body(subject: str, due_on: date, offset_days: int) -> str:
    when = format_jalali(due_on)
    left = f" ({offset_days} روز مانده)" if offset_days else " (امروز)"
    return f"{subject} در تاریخ {when} سررسید می‌شود{left}."


# FR-09 (v0.7.2.5): the marker identifying a "funds now cover the bounced
# cheque" notification, embedded in its body so repeat passes can detect an
# already-sent one (notifications have no idempotency key of their own — the
# reminder_id UNIQUE does not apply to system notifications).
_FUNDS_MARKER = "bounced-cheque-funds-ok"
