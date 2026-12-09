import uuid
from pathlib import Path

from fastapi.concurrency import run_in_threadpool

from app.core.config import settings
from app.storage.base import UploadResult


class LocalStorage:
    """Stores files under UPLOADS_ROOT, served by the app at /uploads."""

    def __init__(self) -> None:
        self.directory = Path(settings.uploads_root) / settings.uploads_avatar_dir

    async def upload(self, data: bytes, *, extension: str) -> UploadResult:
        name = f"{uuid.uuid4()}.{extension}"
        await run_in_threadpool(self._write, name, data)
        path = f"/uploads/{settings.uploads_avatar_dir}/{name}"
        return UploadResult(url=f"{settings.public_base_url}{path}", public_id=name)

    async def delete(self, public_id: str) -> None:
        # Only plain file names are accepted, never paths.
        target = self.directory / Path(public_id).name
        target.unlink(missing_ok=True)

    def _write(self, name: str, data: bytes) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        (self.directory / name).write_bytes(data)
