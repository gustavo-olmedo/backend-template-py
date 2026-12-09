import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.core.schemas import CamelModel

Platform = Literal["ios", "android", "web"]
OptionalText = str | None


class DeviceInfo(CamelModel):
    """Device details sent on login, SSO and device registration."""

    push_token: OptionalText = Field(default=None, max_length=4096)
    locale: OptionalText = Field(default=None, max_length=64)
    timezone: OptionalText = Field(default=None, max_length=64)
    model: OptionalText = Field(default=None, max_length=255)
    os_version: OptionalText = Field(default=None, max_length=64)
    app_version: OptionalText = Field(default=None, max_length=64)


class DeviceOut(CamelModel):
    """Public device shape: push credentials and the owner stay private."""

    id: uuid.UUID
    app_instance_id: uuid.UUID
    platform: Platform
    push_provider: Literal["apns", "fcm", "webpush", "none"]
    locale: str | None
    timezone: str | None
    model: str | None
    os_version: str | None
    app_version: str | None
    last_seen_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
    updated_at: datetime
