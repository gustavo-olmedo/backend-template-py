"""Validate and normalize avatar uploads."""

from io import BytesIO

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 5 * 1024 * 1024
MAX_DIMENSION = 4000
OUTPUT_SIZE = (512, 512)
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
ALLOWED_FORMATS = {"JPEG", "PNG", "GIF", "WEBP"}


def normalize_avatar(data: bytes) -> bytes:
    """Check the real image type and size, then crop to a 512x512 WEBP.

    The format is detected from the content, not from the declared type.
    """
    try:
        with Image.open(BytesIO(data)) as probe:
            image_format = probe.format
            width, height = probe.size
            probe.verify()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise HTTPException(status_code=400, detail="Invalid image content.") from None

    if image_format not in ALLOWED_FORMATS:
        raise HTTPException(
            status_code=400, detail="Unsupported or invalid image file."
        )
    if width > MAX_DIMENSION or height > MAX_DIMENSION:
        raise HTTPException(status_code=400, detail="Image too large (max 4000x4000).")

    try:
        with Image.open(BytesIO(data)) as image:
            image = ImageOps.exif_transpose(image)
            mode = "RGBA" if "A" in image.getbands() else "RGB"
            fitted = ImageOps.fit(image.convert(mode), OUTPUT_SIZE)
            output = BytesIO()
            fitted.save(output, format="WEBP", quality=90)
    except OSError:
        raise HTTPException(status_code=400, detail="Invalid image content.") from None
    return output.getvalue()
