"""Reminder/notification endpoints over HTTP (docs/05 «یادآوری و اعلان»).

The engine side is exercised by tests/services/test_reminders.py; here the API
contract is what matters: envelope shape, auth, isolation between users, and
the dismiss/mark-read flows. `run_engine_once` pins the clock to the fixed test
"time" (Tehran 2026-10-26) so the calendar never depends on the wall clock.
"""

import uuid
from datetime import UTC, datetime

import pytest

from tests.api.helpers import Person, party

pytestmark = pytest.mark.integration

FIXED_NOW = datetime(2026, 10, 26, 9, 0, tzinfo=UTC)  # same "now" as the api Clock


def post_cheque(p: Person, due: str, number: str) -> str:
    body = {
        "direction": "issued",
        "party_id": party(p),
        "cheque_number": f"RN{number}",
        "bank_name": "ملی",
        "amount_rial": 5_000_000 * 10,
        "due_date": due,
    }
    return str(p.data(p.post("/cheques", body), 201)["cheque"]["id"])


def post_debt(p: Person, due: str) -> str:
    body = {
        "party_id": party(p),
        "direction": "payable",
        "amount_rial": 2_000_000 * 10,
        "issued_on": "2026-10-01",
        "due_date": due,
    }
    return str(p.data(p.post("/debts", body), 201)["debt"]["id"])


def run_engine_once() -> None:
    """One scheduler pass against the test database (no broker, fixed clock).

    The engine is disposed after the pass so no connection leaks into pytest's
    unraisable-exception hook (which would fail the whole file).
    """
    from collections.abc import Callable

    from sqlalchemy import Engine

    from app.core.config import Settings
    from app.db.session import create_db_engine, create_session_factory
    from app.jobs.worker import run_reminders_once
    from app.services.reminders import ReminderEngine
    from tests.conftest import TEST_DATABASE_URL

    held: list[Engine] = []

    def factory(settings: Settings, clock: Callable[[], datetime]) -> ReminderEngine:
        engine = create_db_engine(TEST_DATABASE_URL)
        held.append(engine)
        return ReminderEngine(create_session_factory(engine), clock)

    try:
        run_reminders_once(
            Settings(database_url=TEST_DATABASE_URL),
            clock=lambda: FIXED_NOW,
            engine_factory=factory,
        )
    finally:
        for engine in held:
            engine.dispose()


DUE_TODAY = "2026-10-26"  # the fixed clock's Tehran today → offset 0 only
DUE_FAR = "2026-11-05"  # offsets 7/3/0 all in the future → three reminders


def test_notifications_flow_end_to_end(me: Person) -> None:
    post_cheque(me, DUE_TODAY, "1")
    run_engine_once()

    notes = me.data(me.get("/notifications"), 200)
    assert len(notes) == 1
    assert notes[0]["title"].startswith("سررسید چک")
    assert notes[0]["read_at"] is None

    assert me.data(me.get("/notifications/unread-count"), 200)["unread"] == 1

    read = me.data(me.post(f"/notifications/{notes[0]['id']}/read", {}), 200)
    assert read["read_at"] is not None
    assert me.data(me.get("/notifications/unread-count"), 200)["unread"] == 0


def test_read_all_is_idempotent(me: Person) -> None:
    post_cheque(me, DUE_TODAY, "2")
    post_debt(me, DUE_TODAY)
    run_engine_once()

    assert me.data(me.get("/notifications/unread-count"), 200)["unread"] == 2
    me.data(me.post("/notifications/read-all", {}), 200)
    assert me.data(me.get("/notifications/unread-count"), 200)["unread"] == 0
    me.data(me.post("/notifications/read-all", {}), 200)  # second call: still fine
    assert me.data(me.get("/notifications", params={"unread_only": True}), 200) == []


def test_reminders_list_and_dismiss(me: Person) -> None:
    post_cheque(me, DUE_FAR, "3")  # 3 pending reminders (7/3/0)
    run_engine_once()

    reminders = me.data(me.get("/reminders"), 200)
    assert len(reminders) == 3
    assert {r["offset_days"] for r in reminders} == {7, 3, 0}
    assert all(r["status"] == "pending" for r in reminders)

    zero = next(r for r in reminders if r["offset_days"] == 0)
    dismissed = me.data(me.post(f"/reminders/{zero['id']}/dismiss", {}), 200)
    assert dismissed["status"] == "cancelled"
    # cancelled rows leave the list
    assert len(me.data(me.get("/reminders"), 200)) == 2


def test_dismiss_before_due_prevents_notification(me: Person) -> None:
    post_cheque(me, DUE_FAR, "4")
    run_engine_once()  # schedules the three rows; nothing due yet
    reminders = me.data(me.get("/reminders"), 200)
    zero = next(r for r in reminders if r["offset_days"] == 0)
    me.data(me.post(f"/reminders/{zero['id']}/dismiss", {}), 200)

    # simulate "due day": the engine's send pass only sees the two kept rows
    from datetime import date

    from app.db.session import create_db_engine, create_session_factory
    from app.services.reminders import ReminderEngine
    from tests.conftest import TEST_DATABASE_URL

    engine = create_db_engine(TEST_DATABASE_URL)
    try:
        reminder_engine = ReminderEngine(create_session_factory(engine), clock=lambda: FIXED_NOW)
        stats = reminder_engine.send_due(today=date(2026, 11, 5))
        assert stats.sent == 2  # the dismissed offset-0 row never notifies
    finally:
        engine.dispose()
    assert me.data(me.get("/notifications/unread-count"), 200)["unread"] == 2


def test_engine_repeat_run_creates_no_duplicates(me: Person) -> None:
    post_cheque(me, DUE_FAR, "5")
    run_engine_once()
    run_engine_once()  # beat fires every 15 min; duplicates must be absorbed
    assert len(me.data(me.get("/reminders"), 200)) == 3


def test_other_user_sees_nothing(me: Person, other: Person) -> None:
    post_cheque(me, DUE_TODAY, "6")
    run_engine_once()

    assert me.data(me.get("/notifications/unread-count"), 200)["unread"] == 1
    assert other.data(other.get("/notifications/unread-count"), 200)["unread"] == 0
    assert other.data(other.get("/notifications"), 200) == []
    assert other.data(other.get("/reminders"), 200) == []


def test_dismissing_someone_elses_reminder_is_not_found(me: Person, other: Person) -> None:
    post_cheque(me, DUE_FAR, "7")
    run_engine_once()
    mine = me.data(me.get("/reminders"), 200)
    target = next(r for r in mine if r["offset_days"] == 0)

    response = other.post(f"/reminders/{target['id']}/dismiss", {})
    assert response.status_code == 404
    # the owner's row is untouched
    assert (
        next(r for r in me.data(me.get("/reminders"), 200) if r["id"] == target["id"])["status"]
        == "pending"
    )


def test_unauthenticated_requests_are_rejected() -> None:
    from fastapi.testclient import TestClient

    from app.core.config import Settings
    from app.main import create_app
    from tests.conftest import TEST_DATABASE_URL, TEST_REDIS_URL

    app = create_app(
        Settings(
            app_env="test",
            database_url=TEST_DATABASE_URL,
            redis_url=TEST_REDIS_URL,
            log_level="WARNING",
        )
    )
    anonymous = TestClient(app, raise_server_exceptions=False)
    assert anonymous.get("/api/v1/reminders").status_code == 401
    assert anonymous.get("/api/v1/notifications").status_code == 401
    assert anonymous.get("/api/v1/notifications/unread-count").status_code == 401
    assert anonymous.post(f"/api/v1/notifications/{uuid.uuid4()}/read", json={}).status_code == 401
