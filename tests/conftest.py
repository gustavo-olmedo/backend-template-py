"""Integration test setup against a real Postgres database (test_db).

The schema is built once per run with Alembic, so migrations are exercised
too. Every test starts from empty tables plus the seeded roles/permissions.
"""

import asyncio
import os

os.environ["ENVIRONMENT"] = "test"

from collections.abc import AsyncIterator  # noqa: E402

import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool  # noqa: E402

from alembic import command  # noqa: E402
from app.commands.seed_permissions_roles import (  # noqa: E402
    ensure_user,
    seed_permissions_and_roles,
)
from app.core.config import settings  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402

ADMIN_EMAIL = "admin@mail.com"
REGULAR_EMAIL = "regular@mail.com"
PASSWORD = "Password123!"


async def _reset_schema() -> None:
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    await engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    assert settings.postgres_database == "test_db", "tests must use test_db"
    asyncio.run(_reset_schema())
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture
async def sessionmaker() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    async with engine.begin() as conn:
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        await conn.execute(text(f"TRUNCATE {tables} CASCADE"))
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as db:
        roles = await seed_permissions_and_roles(db)
        await ensure_user(
            db,
            email=ADMIN_EMAIL,
            first_name="Ada",
            last_name="Admin",
            role=roles["admin"],
            password=PASSWORD,
        )
        await ensure_user(
            db,
            email=REGULAR_EMAIL,
            first_name="Reggie",
            last_name="Regular",
            role=roles["regular"],
            password=PASSWORD,
        )
        await db.commit()
    yield maker
    await engine.dispose()


@pytest.fixture
async def db(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with sessionmaker() as session:
        yield session


@pytest.fixture
async def client(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncClient]:
    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with sessionmaker() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as http:
        yield http
    app.dependency_overrides.clear()


async def login(
    client: AsyncClient, email: str = ADMIN_EMAIL, password: str = PASSWORD, **extra
):
    response = await client.post(
        "/api/login", json={"email": email, "password": password, **extra}
    )
    assert response.status_code == 201, response.text
    return response


@pytest.fixture
async def admin_client(client: AsyncClient) -> AsyncClient:
    await login(client, ADMIN_EMAIL)
    return client


@pytest.fixture
async def regular_client(client: AsyncClient) -> AsyncClient:
    await login(client, REGULAR_EMAIL)
    return client
