import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import utcnow
from app.devices.schemas import DeviceInfo, Platform
from app.models import Device, User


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
    for field, value in info.model_dump(exclude_unset=True).items():
        setattr(device, field, value)
    device.last_seen_at = utcnow()
    device.revoked_at = None
    await db.flush()
    return device
