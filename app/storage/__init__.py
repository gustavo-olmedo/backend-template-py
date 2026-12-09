from functools import lru_cache

from app.core.config import settings
from app.storage.base import FileStorage, UploadResult


@lru_cache
def get_storage() -> FileStorage:
    """Cloudinary in production or when FILE_STORAGE_DRIVER=cloudinary."""
    if settings.is_production or settings.file_storage_driver == "cloudinary":
        from app.storage.cloudinary import CloudinaryStorage

        return CloudinaryStorage()
    from app.storage.local import LocalStorage

    return LocalStorage()


__all__ = ["FileStorage", "UploadResult", "get_storage"]
