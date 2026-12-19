"""Celery tasks (thin wrappers around the engine, ADR-0008)."""

from __future__ import annotations

from app.jobs.worker import celery_app, run_reminders_once


@celery_app.task(name="app.jobs.tasks.schedule_and_send")  # type: ignore[untyped-decorator]
def schedule_and_send() -> dict[str, int]:
    """Beat entry point: schedule missing reminders, then send the due ones."""
    return run_reminders_once()
