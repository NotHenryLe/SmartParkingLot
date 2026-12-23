"""Uploaded images - plan 4c, Task 7: checked, re-encoded without EXIF, and stored
under media/recognitions/. The files are served only by the authenticated image
endpoint; the public /media mount refuses this folder."""

import io
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from sp_schemas.ids import uuid7

log = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 50_000_000
#: Pillow reports a JPEG that carries a multi-picture segment (many phone photos: a
#: gain map or a large preview) as MPO. It is a JPEG; its first frame is the photo.
FORMATS = {"JPEG", "MPO", "PNG", "WEBP"}
JPEG_QUALITY = 92

#: The folder under the media directory that the public mount must never serve.
FOLDER = "recognitions"

NOT_AN_IMAGE = "Only JPEG, PNG and WebP images are accepted"
TOO_MANY_BYTES = "Image is larger than 15 MB"
TOO_MANY_PIXELS = "Image is larger than 50 megapixels"


class UploadRejected(Exception):
    """An upload the platform refuses; ``status`` is the HTTP status to answer."""

    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


@dataclass
class PreparedImage:
    jpeg: bytes
    width: int
    height: int


def prepare(data: bytes) -> PreparedImage:
    """Validate an upload and re-encode it as an upright JPEG with no EXIF."""
    if not data:
        raise UploadRejected(422, "The file is empty")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadRejected(413, TOO_MANY_BYTES)
    try:
        image = Image.open(io.BytesIO(data))
        if image.format not in FORMATS:
            raise UploadRejected(415, NOT_AN_IMAGE)
        if image.width * image.height > MAX_PIXELS:
            raise UploadRejected(413, TOO_MANY_PIXELS)
        image.load()
    except Image.DecompressionBombError:
        raise UploadRejected(413, TOO_MANY_PIXELS) from None
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise UploadRejected(415, NOT_AN_IMAGE) from None

    upright = ImageOps.exif_transpose(image).convert("RGB")
    # A fresh image from the pixels alone: a JPEG comment or other info would be carried on save.
    upright = Image.frombytes("RGB", upright.size, upright.tobytes())
    out = io.BytesIO()
    # No `exif` argument: Pillow then writes none, so a GPS tag cannot survive.
    upright.save(out, "JPEG", quality=JPEG_QUALITY)
    return PreparedImage(jpeg=out.getvalue(), width=upright.width, height=upright.height)


def store(jpeg: bytes, media_dir: Path, now: datetime) -> str:
    """Write the JPEG to recognitions/YYYY/MM/<uuid7>.jpg; the relative reference."""
    ref = f"{FOLDER}/{now:%Y}/{now:%m}/{uuid7()}.jpg"
    target = Path(media_dir) / ref
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        target.write_bytes(jpeg)
    except OSError:
        # A full disk leaves part of a file, and no row would ever name it.
        discard(ref, media_dir)
        raise
    return ref


def discard(ref: str, media_dir: Path) -> None:
    """Remove a stored image that no row will name."""
    path = path_of(ref, media_dir)
    try:
        path.unlink(missing_ok=True)
    except OSError:
        log.warning("could not remove a stored recognition image", extra={"path": str(path)})


def path_of(ref: str, media_dir: Path) -> Path:
    """The file a reference names. A reference outside recognitions/ is refused."""
    root = (Path(media_dir) / FOLDER).resolve()
    path = (Path(media_dir) / ref).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"Not a recognition image reference: {ref}")
    return path
