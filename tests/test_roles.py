import uuid

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Permission, Role
from tests.conftest import REGULAR_EMAIL, login


async def permission_ids(db: AsyncSession, *names: str) -> list[str]:
    rows = await db.scalars(select(Permission.id).where(Permission.name.in_(names)))
    return [str(row) for row in rows]


async def test_permissions_are_listed_for_signed_in_users(
    regular_client: AsyncClient, client: AsyncClient
) -> None:
    response = await regular_client.get("/api/permissions")

    assert response.status_code == 200
    assert [p["name"] for p in response.json()] == [
        "edit_roles",
        "edit_users",
        "view_roles",
        "view_users",
    ]


async def test_permissions_require_authentication(client: AsyncClient) -> None:
    assert (await client.get("/api/permissions")).status_code == 401


async def test_role_lifecycle(admin_client: AsyncClient, db: AsyncSession) -> None:
    created = await admin_client.post(
        "/api/roles",
        json={
            "name": "moderator",
            "permissionIds": await permission_ids(db, "view_users"),
        },
    )
    assert created.status_code == 201, created.text
    role = created.json()
    assert role["isActive"] is True and role["isSystem"] is False
    assert [p["name"] for p in role["permissions"]] == ["view_users"]

    listed = (await admin_client.get("/api/roles")).json()
    assert {r["name"] for r in listed} == {"admin", "moderator", "regular"}
    assert "isActive" not in listed[0]

    updated = await admin_client.put(
        f"/api/roles/{role['id']}",
        json={
            "name": "editor",
            "permissionIds": await permission_ids(db, "view_users", "edit_users"),
        },
    )
    assert updated.json()["name"] == "editor"
    assert len(updated.json()["permissions"]) == 2

    deleted = await admin_client.delete(f"/api/roles/{role['id']}")
    assert deleted.json()["isActive"] is False
    listed = (await admin_client.get("/api/roles")).json()
    assert "editor" not in {r["name"] for r in listed}


async def test_system_roles_are_protected(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    admin_role = await db.scalar(select(Role).where(Role.name == "admin"))

    rename = await admin_client.put(
        f"/api/roles/{admin_role.id}", json={"name": "superuser"}
    )
    assert rename.status_code == 400

    deleted = await admin_client.delete(f"/api/roles/{admin_role.id}")
    assert deleted.json()["isActive"] is True


async def test_role_validation(admin_client: AsyncClient) -> None:
    empty = await admin_client.post(
        "/api/roles", json={"name": "x", "permissionIds": []}
    )
    unknown = await admin_client.post(
        "/api/roles", json={"name": "x", "permissionIds": [str(uuid.uuid4())]}
    )
    missing = await admin_client.get(f"/api/roles/{uuid.uuid4()}")

    assert empty.status_code == 400
    assert unknown.json()["message"] == "Unknown permission ids"
    assert missing.status_code == 404


async def test_regular_users_can_view_but_not_edit_roles(
    regular_client: AsyncClient,
) -> None:
    assert (await regular_client.get("/api/roles")).status_code == 200
    response = await regular_client.post(
        "/api/roles", json={"name": "x", "permissionIds": [str(uuid.uuid4())]}
    )
    assert response.status_code == 403


async def test_users_of_a_deactivated_role_lose_its_permissions(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    regular = await db.scalar(select(Role).where(Role.name == "regular"))
    regular.is_system = False
    await db.commit()
    await admin_client.delete(f"/api/roles/{regular.id}")
    await admin_client.post("/api/logout")

    await login(admin_client, REGULAR_EMAIL)
    assert (await admin_client.get("/api/users")).status_code == 403
