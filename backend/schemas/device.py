from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Platform = Literal["android", "ios", "web"]


def _strip_required(v: str, field_name: str) -> str:
    if not isinstance(v, str):
        raise ValueError(f"{field_name} must be a string")
    cleaned = v.strip()
    if not cleaned:
        raise ValueError(f"{field_name} cannot be empty")
    return cleaned


class DeviceRegisterRequest(BaseModel):
    device_id: str = Field(min_length=1, max_length=256)
    fcm_token: str = Field(min_length=1, max_length=4096)
    platform: Platform = "android"

    @field_validator("device_id")
    @classmethod
    def validate_device_id(cls, v: str) -> str:
        return _strip_required(v, "device_id")

    @field_validator("fcm_token")
    @classmethod
    def validate_fcm_token(cls, v: str) -> str:
        return _strip_required(v, "fcm_token")

    @field_validator("platform", mode="before")
    @classmethod
    def normalize_platform(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip().lower()
        return v


class DeviceRegisterResponse(BaseModel):
    status: str = "registered"
    device_id: str
    platform: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class DeviceDeactivateRequest(BaseModel):
    device_id: str = Field(min_length=1, max_length=256)

    @field_validator("device_id")
    @classmethod
    def validate_device_id(cls, v: str) -> str:
        return _strip_required(v, "device_id")


class DeviceDeactivateResponse(BaseModel):
    status: str
    device_id: str
    deactivated: bool
