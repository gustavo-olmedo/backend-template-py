import uuid
from collections.abc import Sequence

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.sessions import revoke_device_sessions
from app.core.database import utcnow
from app.devices.schemas import DeviceInfo, Platform, RegisterDeviceIn
from app.models import Device, User

DEFAULT_PUSH_PROVIDER = {"ios": "apns", "android": "fcm", "web": "none"}


async def upsert_by_instance(
    db: AsyncSession,
    user: User,
    app_instance_id: uuid.UUID,
    platform: Platform,
    info: DeviceInfo,
) -> Device:
    """Create or refresh the user's device for this app installation.

    Signing in again from a revoked device registers it again. The caller
    commits.
    """
    device = await db.scalar(
        select(Device).where(
            Device.user_id == user.id, Device.app_instance_id == app_instance_id
        )
    )
    if device is None:
        device = Device(user_id=user.id, app_instance_id=app_instance_id)
        db.add(device)
    device.platform = platform
    fields = info.model_dump(include=set(DeviceInfo.model_fields), exclude_unset=True)
    for field, value in fields.items():
        setattr(device, field, value)
    if device.push_token and device.push_provider == "none":
        device.push_provider = DEFAULT_PUSH_PROVIDER[platform]
    device.last_seen_at = utcnow()
    device.revoked_at = None
    await db.flush()
    return device


async def register(db: AsyncSession, user: User, body: RegisterDeviceIn) -> Device:
    device = await upsert_by_instance(
        db, user, body.app_instance_id, body.platform, body
    )
    if body.push_provider is not None:
        device.push_provider = body.push_provider
    if body.webpush is not None:
        device.push_provider = "webpush"
        device.webpush_endpoint = body.webpush.endpoint
        device.webpush_p256dh = body.webpush.p256dh
        device.webpush_auth = body.webpush.auth
    await db.flush()
    return device


async def heartbeat(db: AsyncSession, user: User, app_instance_id: uuid.UUID) -> None:
    """Bump last_seen_at of an active device. Revoked devices are ignored."""
    await db.execute(
        update(Device)
        .where(
            Device.user_id == user.id,
            Device.app_instance_id == app_instance_id,
            Device.revoked_at.is_(None),
        )
        .values(last_seen_at=utcnow())
    )


async def get_owned(db: AsyncSession, user: User, device_id: uuid.UUID) -> Device:
    device = await db.scalar(
        select(Device).where(Device.id == device_id, Device.user_id == user.id)
    )
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    return device


async def update_push_token(
    db: AsyncSession, user: User, device_id: uuid.UUID, token: str | None
) -> None:
    device = await get_owned(db, user, device_id)
    if device.revoked_at is not None:
        raise HTTPException(status_code=400, detail="Device is revoked")
    device.push_token = token
    if token and device.push_provider == "none":
        device.push_provider = DEFAULT_PUSH_PROVIDER[device.platform]
    device.last_seen_at = utcnow()


async def list_active(
    db: AsyncSession, user: User, *, limit: int = 50, offset: int = 0
) -> Sequence[Device]:
    query = (
        select(Device)
        .where(Device.user_id == user.id, Device.revoked_at.is_(None))
        .order_by(Device.last_seen_at.desc().nulls_last(), Device.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return (await db.scalars(query)).all()


async def revoke(db: AsyncSession, user: User, device_id: uuid.UUID) -> None:
    """Revoke the device and every active session tied to it.

    Its refresh tokens stop working at once. Signing in again from the same
    app installation registers it again with a new session.
    """
    device = await get_owned(db, user, device_id)
    if device.revoked_at is not None:
        return
    device.revoked_at = utcnow()
    await revoke_device_sessions(db, device.id)
