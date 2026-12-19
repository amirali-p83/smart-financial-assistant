"""ReminderEngine + ReminderService tests (phase 6, FR-09).

The engine runs as the system actor but scopes RLS per user; every test here
uses the same session_factory the real worker would get. The fixed clock says
Tehran today = 2026-10-26 (actors.FIXED_NOW).
"""

from collections.abc import Callable
from datetime import date

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.domain.enums import ChequeDirection, DebtDirection, ReminderSource, ReminderStatus
from app.models import JobRun, Notification, Reminder
from app.services.reminders import ReminderEngine, ReminderService
from app.services.schemas import ChequeResult, CreateCheque, CreateDebt, DebtResult, SettleDebt
from tests.services.actors import FIXED_NOW, TODAY, Actor

pytestmark = pytest.mark.integration

TOMAN = 10
IN_10_DAYS = date(2026, 11, 5)  # due date comfortably in the future
DUE_TODAY = date(2026, 10, 26)  # offset 0 → remind_on == today
CHEQUE_PARTY = "تأمین‌کننده آزمون"
DEBT_PARTY = "قرض‌دهنده آزمون"


def make_engine(session_factory: sessionmaker[Session]) -> ReminderEngine:
    return ReminderEngine(session_factory, clock=lambda: FIXED_NOW)


def issue_cheque(me: Actor, due: date, number: str = "1") -> ChequeResult:
    return me.cheques.create_cheque(
        CreateCheque(
            direction=ChequeDirection.ISSUED,
            party_id=me.party(CHEQUE_PARTY),
            cheque_number=f"R{number}",
            bank_name="ملی",
            amount_rial=5_000_000 * TOMAN,
            due_date=due,
        )
    )


def open_debt(me: Actor, due: date) -> DebtResult:
    return me.debts.create_debt(
        CreateDebt(
            party_id=me.party(DEBT_PARTY),
            direction=DebtDirection.PAYABLE,
            amount_rial=2_000_000 * TOMAN,
            issued_on=date(2026, 10, 1),
            due_date=due,
        )
    )


def reminders_of(me: Actor) -> list[Reminder]:
    return list(me.session.query(Reminder).filter(Reminder.user_id == me.user_id).all())


def notifications_of(me: Actor) -> list[Notification]:
    return list(me.session.query(Notification).filter(Notification.user_id == me.user_id).all())


# ------------------------------------------------------------------ scheduling


def test_schedule_creates_offset_rows_per_source(me: Actor) -> None:
    issue_cheque(me, IN_10_DAYS)
    stats = make_engine(me._factory).schedule_all(today=TODAY)

    assert stats.users >= 1
    rows = reminders_of(me)
    # default offsets {7,3,0} → three rows for the cheque
    assert {r.offset_days for r in rows} == {7, 3, 0}
    assert all(r.source_type == ReminderSource.CHEQUE for r in rows)
    assert all(r.status == ReminderStatus.PENDING for r in rows)
    # remind_on = due - offset
    for r in rows:
        assert r.remind_on == date.fromordinal(IN_10_DAYS.toordinal() - r.offset_days)


def test_schedule_is_idempotent_no_duplicate_rows(me: Actor) -> None:
    issue_cheque(me, IN_10_DAYS)
    engine = make_engine(me._factory)
    first = engine.schedule_all(today=TODAY)
    second = engine.schedule_all(today=TODAY)

    assert first.scheduled >= 3
    assert second.scheduled == 0  # UNIQUE absorbed every re-insert
    assert len(reminders_of(me)) == 3


def test_debts_without_due_date_are_not_scheduled(me: Actor) -> None:
    me.debts.create_debt(
        CreateDebt(
            party_id=me.party(),
            direction=DebtDirection.PAYABLE,
            amount_rial=1_000 * TOMAN,
            issued_on=date(2026, 10, 1),
            due_date=None,
        )
    )
    stats = make_engine(me._factory).schedule_all(today=TODAY)
    assert reminders_of(me) == []
    assert stats.scheduled == 0


def test_settled_debt_is_not_scheduled(me: Actor) -> None:
    account = me.account(opening=100 * TOMAN)
    debt = open_debt(me, DUE_TODAY)
    me.debts.settle_debt(
        debt.debt.id,
        SettleDebt(amount_rial=2_000_000 * TOMAN, account_id=account, paid_on=date(2026, 10, 20)),
    )
    make_engine(me._factory).schedule_all(today=TODAY)
    assert reminders_of(me) == []  # settled → nothing to remind


# --------------------------------------------------------------------- sending


def test_send_due_creates_one_notification_per_reminder(me: Actor) -> None:
    issue_cheque(me, DUE_TODAY)  # offsets 7/3 are past → only offset 0
    engine = make_engine(me._factory)
    engine.schedule_all(today=TODAY)
    stats = engine.send_due(today=TODAY)

    assert stats.sent == 1
    (note,) = notifications_of(me)
    assert note.title.startswith("سررسید چک")
    assert "امروز" in note.body
    assert CHEQUE_PARTY in note.title


def test_send_due_is_idempotent_and_marks_sent(me: Actor) -> None:
    issue_cheque(me, DUE_TODAY)
    engine = make_engine(me._factory)
    engine.schedule_all(today=TODAY)
    first = engine.send_due(today=TODAY)
    second = engine.send_due(today=TODAY)

    assert first.sent == 1 and second.sent == 0  # no pending rows left
    assert len(notifications_of(me)) == 1


def test_future_reminders_are_not_sent_early(me: Actor) -> None:
    issue_cheque(me, IN_10_DAYS)  # earliest remind_on = 2026-10-29 (offset 7)
    engine = make_engine(me._factory)
    engine.schedule_all(today=TODAY)
    stats = engine.send_due(today=TODAY)
    assert stats.sent == 0
    assert notifications_of(me) == []


def test_debt_notification_mentions_party_and_direction(me: Actor) -> None:
    open_debt(me, DUE_TODAY)
    engine = make_engine(me._factory)
    engine.schedule_all(today=TODAY)
    engine.send_due(today=TODAY)

    (note,) = notifications_of(me)
    assert note.title.startswith("سررسید بدهی")
    assert DEBT_PARTY in note.title
    assert "بدهی به" in note.body


# ------------------------------------------------------- user-facing service


def test_dismiss_cancels_pending_reminder(me: Actor) -> None:
    issue_cheque(me, DUE_TODAY)
    engine = make_engine(me._factory)
    engine.schedule_all(today=TODAY)
    target = next(r for r in reminders_of(me) if r.offset_days == 0)

    view = ReminderService(me.session, me.ctx).dismiss(target.id)
    assert view.status == ReminderStatus.CANCELLED
    engine.send_due(today=TODAY)  # dismissed → must not notify
    assert notifications_of(me) == []


def test_notifications_mark_read_and_count(me: Actor) -> None:
    issue_cheque(me, DUE_TODAY)
    engine = make_engine(me._factory)
    engine.schedule_all(today=TODAY)
    engine.send_due(today=TODAY)

    service = ReminderService(me.session, me.ctx)
    assert service.unread_count() == 1
    notes = service.list_notifications()
    assert len(notes) == 1
    service.mark_read(notes[0].id)
    assert service.unread_count() == 0
    service.mark_all_read()  # idempotent
    assert service.list_notifications(unread_only=True) == []


# ------------------------------------------------------------------ isolation


def test_reminders_are_isolated_per_user(me: Actor, make_actor: Callable[[], Actor]) -> None:
    other = make_actor()
    issue_cheque(me, DUE_TODAY, "1")
    issue_cheque(other, DUE_TODAY, "2")

    make_engine(me._factory).schedule_all(today=TODAY)

    mine = ReminderService(me.session, me.ctx).list_reminders()
    theirs = ReminderService(other.session, other.ctx).list_reminders()
    assert len(mine) == 1 and len(theirs) == 1  # DUE_TODAY → only offset 0
    assert {r.id for r in mine}.isdisjoint({r.id for r in theirs})


def test_job_runs_recorded(me: Actor) -> None:
    issue_cheque(me, DUE_TODAY)
    engine = make_engine(me._factory)
    engine.schedule_all(today=TODAY)
    engine.send_due(today=TODAY)

    names = {j.job_name for j in me.session.query(JobRun).all()}
    assert names == {"reminder.schedule", "reminder.send"}
