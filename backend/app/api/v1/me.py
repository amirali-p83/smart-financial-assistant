from fastapi import APIRouter, Depends, Request

from app.api.auth_schemas import SettingsUpdate, SettingsView
from app.api.deps import current_user, get_auth_service, write_rate_limit
from app.api.schemas import ApiResponse, respond
from app.models import User
from app.services.auth import AuthService

router = APIRouter(prefix="/me", tags=["me"])


@router.get("/settings", response_model=ApiResponse[SettingsView])
def read_settings(
    request: Request,
    user: User = Depends(current_user),
    auth: AuthService = Depends(get_auth_service),
) -> ApiResponse[SettingsView]:
    return respond(request, SettingsView.model_validate(auth.get_settings(user.id)))


@router.patch(
    "/settings",
    response_model=ApiResponse[SettingsView],
    dependencies=[Depends(write_rate_limit)],
)
def update_settings(
    body: SettingsUpdate,
    request: Request,
    user: User = Depends(current_user),
    auth: AuthService = Depends(get_auth_service),
) -> ApiResponse[SettingsView]:
    updated = auth.update_settings(
        user.id, display_unit=body.display_unit, reminder_offsets=body.reminder_offsets
    )
    return respond(request, SettingsView.model_validate(updated))
