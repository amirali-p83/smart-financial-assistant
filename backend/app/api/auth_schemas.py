import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.api.schemas import ApiModel


class RegisterRequest(ApiModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)
    full_name: str | None = Field(default=None, max_length=200)
    business_name: str | None = Field(default=None, max_length=200)


class LoginRequest(ApiModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class UserView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str | None
    business_name: str | None
    created_at: datetime


class SettingsView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    display_unit: Literal["toman", "rial"]
    reminder_offsets: list[int]


class SettingsUpdate(ApiModel):
    display_unit: Literal["toman", "rial"] | None = None
    reminder_offsets: list[int] | None = Field(default=None, max_length=20)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - a label, not a secret
    expires_in: int  # seconds
    user: UserView


class MeView(BaseModel):
    user: UserView
    settings: SettingsView
