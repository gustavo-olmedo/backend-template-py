import uuid

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Device
from tests.conftest import REGULAR_EMAIL, login

PUBLIC_FIELDS = {
    "id",
    "appInstanceId",
    "platform",
    "pushProvider",
    "locale",
    "timezone",
    "model",
    "osVersion",
    "appVersion",
    "lastSeenAt",
    "revokedAt",
    "createdAt",
    "updatedAt",
}


async def register(client: AsyncClient, **extra) -> str:
    response = await client.post(
        "/api/devices/register",
        json={"appInstanceId": str(uuid.uuid4()), "platform": "web", **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def test_register_and_list_devices_without_secrets(
    regular_client: AsyncClient,
) -> None:
    await register(
        regular_client,
        pushToken="secret-token",
        platform="android",
        locale="en-US",
        timezone="Europe/Lisbon",
    )
    await register(
        regular_client,
        webpush={"endpoint": "https://push.example/x", "p256dh": "k", "auth": "a"},
    )

    devices = (await regular_client.get("/api/devices")).json()

    assert len(devices) == 2
    assert all(set(device) == PUBLIC_FIELDS for device in devices)
    assert {d["pushProvider"] for d in devices} == {"fcm", "webpush"}


async def test_register_is_idempotent_per_app_instance(
    regular_client: AsyncClient,
) -> None:
    instance = str(uuid.uuid4())
    first = await register(regular_client, appInstanceId=instance)
    second = await register(regular_client, appInstanceId=instance, model="Pixel")

    assert first == second
    devices = (await regular_client.get("/api/devices")).json()
    assert [d["model"] for d in devices] == ["Pixel"]


async def test_heartbeat_updates_last_seen(
    regular_client: AsyncClient, db: AsyncSession
) -> None:
    instance = uuid.uuid4()
    device_id = await register(regular_client, appInstanceId=str(instance))
    before = (await db.get(Device, uuid.UUID(device_id))).last_seen_at

    response = await regular_client.post(
        "/api/devices/heartbeat", json={"appInstanceId": str(instance)}
    )

    assert response.status_code == 201
    assert response.json() == {"ok": True}
    db.expire_all()
    assert (await db.get(Device, uuid.UUID(device_id))).last_seen_at > before


async def test_update_push_token(regular_client: AsyncClient) -> None:
    device_id = await register(regular_client, platform="ios")

    response = await regular_client.patch(
        f"/api/devices/{device_id}/token", json={"pushToken": "apns-token"}
    )

    assert response.json() == {"ok": True}
    device = (await regular_client.get("/api/devices")).json()[0]
    assert device["pushProvider"] == "apns"


async def test_revoking_a_device_ends_its_sessions(
    client: AsyncClient, db: AsyncSession
) -> None:
    instance = uuid.uuid4()
    await login(client, REGULAR_EMAIL, appInstanceId=str(instance), platform="ios")
    device_id = await db.scalar(
        select(Device.id).where(Device.app_instance_id == instance)
    )

    response = await client.delete(f"/api/devices/{device_id}")

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    # The session of that device was the one making the request.
    assert (await client.get("/api/user")).status_code == 401
    assert (await client.post("/api/token/refresh")).status_code == 401

    # Heartbeats from a revoked device are ignored.
    await login(client, REGULAR_EMAIL)
    device = await db.get(Device, device_id)
    seen = device.last_seen_at
    await client.post("/api/devices/heartbeat", json={"appInstanceId": str(instance)})
    await db.refresh(device)
    assert device.last_seen_at == seen
    assert (await client.get("/api/devices")).json() == []


async def test_signing_in_again_reactivates_a_revoked_device(
    client: AsyncClient,
) -> None:
    instance = str(uuid.uuid4())
    await login(client, REGULAR_EMAIL, appInstanceId=instance)
    device_id = (await client.get("/api/devices")).json()[0]["id"]
    await client.delete(f"/api/devices/{device_id}")

    await login(client, REGULAR_EMAIL, appInstanceId=instance)

    devices = (await client.get("/api/devices")).json()
    assert [d["id"] for d in devices] == [device_id]


async def test_devices_are_private_to_their_owner(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    device_id = await register(admin_client)
    await admin_client.post("/api/logout")
    await login(admin_client, REGULAR_EMAIL)

    assert (await admin_client.get("/api/devices")).json() == []
    assert (await admin_client.delete(f"/api/devices/{device_id}")).status_code == 404
    token = await admin_client.patch(
        f"/api/devices/{device_id}/token", json={"pushToken": "x"}
    )
    assert token.status_code == 404
    assert (await admin_client.delete("/api/devices/not-a-uuid")).status_code == 400
