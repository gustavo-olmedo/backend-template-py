import cloudinary
import cloudinary.uploader
from fastapi.concurrency import run_in_threadpool

from app.core.config import settings
from app.storage.base import UploadResult


class CloudinaryStorage:
    def __init__(self) -> None:
        cloudinary.config(
            cloud_name=settings.cloudinary_cloud_name,
            api_key=settings.cloudinary_api_key,
            api_secret=settings.cloudinary_api_secret,
            secure=True,
        )

    async def upload(self, data: bytes, *, extension: str) -> UploadResult:
        result = await run_in_threadpool(
            cloudinary.uploader.upload,
            data,
            folder=settings.cloudinary_folder,
            resource_type="image",
            format=extension,
            overwrite=True,
            invalidate=True,
        )
        return UploadResult(url=result["secure_url"], public_id=result["public_id"])

    async def delete(self, public_id: str) -> None:
        await run_in_threadpool(
            cloudinary.uploader.destroy, public_id, resource_type="image"
        )
