from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class UploadResult:
    url: str
    # What delete() needs later: a file name locally, the public id on Cloudinary.
    public_id: str


class FileStorage(Protocol):
    async def upload(self, data: bytes, *, extension: str) -> UploadResult: ...

    async def delete(self, public_id: str) -> None: ...
