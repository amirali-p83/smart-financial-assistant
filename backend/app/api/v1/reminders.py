"""Reminder and notification endpoints (docs/05 «یادآوری و اعلان», phase 6).

Reads are the user's own rows (RLS); dismiss/mark-read are the only writes and
are rate-limited like every other mutating endpoint. The unread count gets its
own light endpoint because the top bar polls it.
"""

import uuid

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import current_user, reminder_service, write_rate_limit
from app.api.schemas import ApiResponse, respond
from app.models import User
from app.services.reminders import (
    NotificationView,
    ReminderService,
    ReminderView,
    UnreadCountView,
)

router = APIRouter(tags=["reminders"])


@router.get("/reminders", response_model=ApiResponse[list[ReminderView]])
def list_reminders(
    request: Request,
    user: User = Depends(current_user),
    reminders: ReminderService = Depends(reminder_service),
) -> ApiResponse[list[ReminderView]]:
    return respond(request, reminders.list_reminders())


@router.post(
    "/reminders/{reminder_id}/dismiss",
    response_model=ApiResponse[ReminderView],
    dependencies=[Depends(write_rate_limit)],
)
def dismiss_reminder(
    reminder_id: uuid.UUID,
    request: Request,
    user: User = Depends(current_user),
    reminders: ReminderService = Depends(reminder_service),
) -> ApiResponse[ReminderView]:
    return respond(request, reminders.dismiss(reminder_id))


@router.get("/notifications", response_model=ApiResponse[list[NotificationView]])
def list_notifications(
    request: Request,
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=100),
    user: User = Depends(current_user),
    reminders: ReminderService = Depends(reminder_service),
) -> ApiResponse[list[NotificationView]]:
    return respond(request, reminders.list_notifications(unread_only=unread_only, limit=limit))


@router.get("/notifications/unread-count", response_model=ApiResponse[UnreadCountView])
def unread_count(
    request: Request,
    user: User = Depends(current_user),
    reminders: ReminderService = Depends(reminder_service),
) -> ApiResponse[UnreadCountView]:
    return respond(request, UnreadCountView(unread=reminders.unread_count()))


@router.post(
    "/notifications/{notification_id}/read",
    response_model=ApiResponse[NotificationView],
    dependencies=[Depends(write_rate_limit)],
)
def mark_notification_read(
    notification_id: uuid.UUID,
    request: Request,
    user: User = Depends(current_user),
    reminders: ReminderService = Depends(reminder_service),
) -> ApiResponse[NotificationView]:
    return respond(request, reminders.mark_read(notification_id))


@router.post(
    "/notifications/read-all",
    response_model=ApiResponse[UnreadCountView],
    dependencies=[Depends(write_rate_limit)],
)
def mark_all_notifications_read(
    request: Request,
    user: User = Depends(current_user),
    reminders: ReminderService = Depends(reminder_service),
) -> ApiResponse[UnreadCountView]:
    return respond(request, reminders.mark_all_read())
