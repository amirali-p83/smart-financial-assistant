"""Celery application: background reminder jobs (ADR-0008, phase 6).

Separate processes from the API:

* worker — `uv run celery -A app.jobs.worker worker -l INFO` (executes the tasks)
* beat   — `uv run celery -A app.jobs.worker beat -l INFO` (exactly one instance;
           triggers `schedule_and_send` every REMINDER_INTERVAL_MINUTES)

Redis is the broker (same Redis the API already uses for rate limiting). The
tasks are idempotent: repeat runs are absorbed by the reminders/notifications
UNIQUE constraints, so an at-least-once beat (or a manual re-run) is always safe.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from celery import Celery
from celery.schedules import crontab

from app.core.config import Settings
from app.db.session import create_db_engine, create_session_factory
from app.services.reminders import ReminderEngine

logger = logging.getLogger("app.jobs")

REMINDER_INTERVAL_MINUTES = 15  # due reminders reach the user within ~15 minutes


def make_celery(settings: Settings | None = None) -> Celery:
    """Build the Celery app. `settings` is injectable for tests."""
    settings = settings or Settings()
    app = Celery(
        "sfa",
        broker=settings.redis_url,
        backend=settings.redis_url,
        include=["app.jobs.tasks"],
    )
    app.conf.update(
        timezone="Asia/Tehran",
        enable_utc=True,
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        # At-least-once delivery: idempotent tasks make duplicates harmless.
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        beat_schedule={
            "reminders-schedule-and-send": {
                "task": "app.jobs.tasks.schedule_and_send",
                "schedule": crontab(minute=f"*/{REMINDER_INTERVAL_MINUTES}"),
            },
        },
    )
    return app


celery_app = make_celery()


def run_reminders_once(
    settings: Settings | None = None,
    clock: Callable[[], datetime] | None = None,
    engine_factory: Callable[[Settings, Callable[[], datetime]], ReminderEngine] | None = None,
) -> dict[str, int]:
    """One full scheduler pass, outside Celery (task, tests, CLI).

    `clock` and `engine_factory` are injectable so tests can pin "today" and
    dispose the engine's connections; production leaves them at the defaults.
    """
    settings = settings or Settings()
    clock = clock or (lambda: datetime.now(UTC))
    if engine_factory is not None:
        engine = engine_factory(settings, clock)
    else:
        engine = ReminderEngine(
            create_session_factory(create_db_engine(settings.database_url)), clock
        )
    scheduled = engine.schedule_all()
    sent = engine.send_due()
    logger.info(
        "reminder_run users=%d scheduled=%d sent=%d failed=%d",
        scheduled.users,
        scheduled.scheduled,
        sent.sent,
        scheduled.failed + sent.failed,
    )
    return {
        "users": scheduled.users,
        "scheduled": scheduled.scheduled,
        "sent": sent.sent,
        "failed": scheduled.failed + sent.failed,
    }
