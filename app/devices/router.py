import uuid
from collections.abc import Sequence

from fastapi import APIRouter

from app.auth.dependencies import CurrentUser
from app.core.database import DbSession
from app.core.schemas import OkResponse
from app.devices import service
from app.devices.schemas import (
    DeviceIdOut,
    DeviceOut,
    HeartbeatIn,
    PushTokenIn,
    RegisterDeviceIn,
)
from app.models import Device

router = APIRouter(prefix="/devices", tags=["devices"])


@router.post("/register", status_code=201, response_model=DeviceIdOut)
async def register_device(
    body: RegisterDeviceIn, user: CurrentUser, db: DbSession
) -> Device:
    device = await service.register(db, user, body)
    await db.commit()
    return device


# Mobile: on foreground/resume. Web: on page load or visibility change,
# throttled by the client.
@router.post("/heartbeat", status_code=201, response_model=OkResponse)
async def heartbeat(body: HeartbeatIn, user: CurrentUser, db: DbSession) -> OkResponse:
    await service.heartbeat(db, user, body.app_instance_id)
    await db.commit()
    return OkResponse()


@router.patch("/{device_id}/token", response_model=OkResponse)
async def update_push_token(
    device_id: uuid.UUID, body: PushTokenIn, user: CurrentUser, db: DbSession
) -> OkResponse:
    await service.update_push_token(db, user, device_id, body.push_token)
    await db.commit()
    return OkResponse()


@router.get("", response_model=list[DeviceOut])
async def list_devices(user: CurrentUser, db: DbSession) -> Sequence[Device]:
    return await service.list_active(db, user)


@router.delete("/{device_id}", response_model=OkResponse)
async def revoke_device(
    device_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> OkResponse:
    await service.revoke(db, user, device_id)
    await db.commit()
    return OkResponse()
