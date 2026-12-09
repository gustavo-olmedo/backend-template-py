from io import BytesIO
from pathlib import Path

import pytest
from httpx import AsyncClient
from PIL import Image

from app.core.config import settings
from app.users.router import avatar_limiter

AVATARS = Path(settings.uploads_root) / settings.uploads_avatar_dir


@pytest.fixture(autouse=True)
def reset_limiter() -> None:
    avatar_limiter.reset()


def image_bytes(size: tuple[int, int] = (800, 600), fmt: str = "PNG") -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(buffer, format=fmt)
    return buffer.getvalue()


async def upload(client: AsyncClient, data: bytes, content_type: str = "image/png"):
    return await client.patch(
        "/api/users/me/avatar", files={"avatar": ("me.png", data, content_type)}
    )


async def test_avatar_is_normalized_stored_and_served(
    regular_client: AsyncClient,
) -> None:
    response = await upload(regular_client, image_bytes())

    assert response.status_code == 200, response.text
    user = response.json()
    assert user["avatarUrl"].startswith("http://localhost:8000/uploads/avatars/")
    stored = AVATARS / user["avatarPublicId"]
    with Image.open(stored) as image:
        assert (image.format, image.size) == ("WEBP", (512, 512))

    served = await regular_client.get(f"/uploads/avatars/{user['avatarPublicId']}")
    assert served.status_code == 200

    # Replacing the avatar removes the previous file.
    replaced = await upload(regular_client, image_bytes(fmt="JPEG"), "image/jpeg")
    assert replaced.status_code == 200
    assert not stored.exists()
    assert (AVATARS / replaced.json()["avatarPublicId"]).exists()


@pytest.mark.parametrize(
    ("data", "content_type", "message"),
    [
        (b"not an image", "image/png", "Invalid image content."),
        (image_bytes(), "application/pdf", "Only JPEG, PNG, GIF, WEBP are allowed"),
        (image_bytes(fmt="BMP"), "image/png", "Unsupported or invalid image file."),
        (image_bytes((4001, 10)), "image/png", "Image too large (max 4000x4000)."),
    ],
)
async def test_invalid_avatars_are_rejected(
    regular_client: AsyncClient, data: bytes, content_type: str, message: str
) -> None:
    response = await upload(regular_client, data, content_type)

    assert response.status_code == 400
    assert response.json()["message"] == message


async def test_avatar_uploads_are_rate_limited(regular_client: AsyncClient) -> None:
    data = image_bytes((64, 64))
    statuses = [(await upload(regular_client, data)).status_code for _ in range(6)]

    assert statuses == [200] * 5 + [429]


async def test_avatar_requires_authentication(client: AsyncClient) -> None:
    assert (await upload(client, image_bytes())).status_code == 401
