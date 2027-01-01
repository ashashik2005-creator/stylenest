"""Secure JPG/PNG validation, EXIF stripping, resizing, and safe local storage."""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping
from io import BytesIO
from pathlib import Path
from typing import NotRequired, TypedDict

from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.datastructures import FileStorage

from services.blob_storage import (
    BlobStorageError,
    delete_private_blobs,
    get_private_blob,
    put_private_blob,
)

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png"}
ALLOWED_FORMATS = {"JPEG", "PNG"}
ALLOWED_MIMETYPES = {"image/jpeg", "image/jpg", "image/png"}

MAX_DISPLAY_SIZE = (1200, 1400)
MAX_THUMB_SIZE = (480, 600)


class ImageValidationError(ValueError):
    """Raised when an uploaded file fails type, format, or size validation."""


class ImageStorageError(RuntimeError):
    """Raised when an upload cannot be persisted to its configured storage."""


class SavedImage(TypedDict):
    image_file: str
    thumb_file: str
    local_image_file: NotRequired[str]
    local_thumb_file: NotRequired[str]
    width: int
    height: int


def validate_and_save_image(
    file_storage: FileStorage | None,
    upload_folder: str,
    max_bytes: int = 8 * 1024 * 1024,
    use_blob_storage: bool = False,
) -> SavedImage:
    """Validate an uploaded JPG/PNG, strip EXIF, resize, save display + thumb files."""
    if file_storage is None or not file_storage.filename:
        raise ImageValidationError("Please select an image file.")

    ext = Path(file_storage.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ImageValidationError("Only JPG and PNG images are allowed.")

    mime = (file_storage.mimetype or "").lower().split(";", 1)[0].strip()
    if mime and mime not in ALLOWED_MIMETYPES:
        raise ImageValidationError("Unsupported image type. Upload a JPG or PNG file.")

    raw = file_storage.read()
    if not raw:
        raise ImageValidationError("The uploaded file is empty.")
    if len(raw) > max_bytes:
        limit_mb = max(1, round(max_bytes / (1024 * 1024)))
        raise ImageValidationError(f"Image must be {limit_mb} MB or smaller.")

    # Verify real image structure first
    try:
        with Image.open(BytesIO(raw)) as probe:
            fmt = (probe.format or "").upper()
            if fmt not in ALLOWED_FORMATS:
                raise ImageValidationError("File contents must be a valid JPG or PNG image.")
            probe.verify()
    except ImageValidationError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise ImageValidationError("Could not read this image. Please upload a valid JPG or PNG.") from exc

    # Re-open, auto-orient from EXIF, strip metadata by saving clean pixel data
    try:
        with Image.open(BytesIO(raw)) as img:
            oriented = ImageOps.exif_transpose(img)
            if oriented.mode in ("RGBA", "LA") or (oriented.mode == "P" and "transparency" in oriented.info):
                # Preserve clean light background when converting to JPEG/RGB display
                rgb = Image.new("RGB", oriented.size, (255, 255, 255))
                alpha = oriented.convert("RGBA")
                rgb.paste(alpha, mask=alpha.split()[3])
                clean = rgb
            else:
                clean = oriented.convert("RGB")

            if clean.width < 32 or clean.height < 32:
                raise ImageValidationError("Image is too small (minimum 32×32 pixels).")

            base = Path(upload_folder).resolve()
            base.mkdir(parents=True, exist_ok=True)

            uid = uuid.uuid4().hex
            display_name = f"{uid}.jpg"
            thumb_name = f"{uid}_thumb.jpg"

            display_img = clean.copy()
            display_img.thumbnail(MAX_DISPLAY_SIZE, Image.Resampling.LANCZOS)
            display_img.save(base / display_name, format="JPEG", quality=86, optimize=True)

            thumb_img = clean.copy()
            thumb_img.thumbnail(MAX_THUMB_SIZE, Image.Resampling.LANCZOS)
            thumb_img.save(base / thumb_name, format="JPEG", quality=82, optimize=True)

            if use_blob_storage:
                uploaded: list[str] = []
                try:
                    image_key = put_private_blob(
                        f"wardrobe/{uid}.jpg",
                        (base / display_name).read_bytes(),
                        "image/jpeg",
                    )
                    uploaded.append(image_key)
                    thumb_key = put_private_blob(
                        f"wardrobe/{uid}_thumb.jpg",
                        (base / thumb_name).read_bytes(),
                        "image/jpeg",
                    )
                    uploaded.append(thumb_key)
                except BlobStorageError as exc:
                    try:
                        delete_private_blobs(uploaded)
                    except BlobStorageError as cleanup_exc:
                        raise ImageStorageError(
                            "Could not save your photo to cloud storage. Please try again."
                        ) from cleanup_exc
                    raise ImageStorageError(
                        "Could not save your photo to cloud storage. Please try again."
                    ) from exc

                return {
                    "image_file": f"blob:{image_key}",
                    "thumb_file": f"blob:{thumb_key}",
                    "local_image_file": display_name,
                    "local_thumb_file": thumb_name,
                    "width": display_img.width,
                    "height": display_img.height,
                }

            return {
                "image_file": display_name,
                "thumb_file": thumb_name,
                "width": display_img.width,
                "height": display_img.height,
            }
    except ImageValidationError:
        raise
    except (OSError, ValueError) as exc:
        raise ImageValidationError("Failed to process image file.") from exc


def safe_resolve_upload(upload_folder: str, filename: str | None) -> Path | None:
    """Resolve a local upload or cache an authorized private Blob image."""
    if not filename:
        return None

    if filename.startswith("blob:"):
        cache_path = _blob_cache_path(upload_folder, filename)
        if cache_path is None:
            return None
        if not cache_path.is_file():
            try:
                raw = get_private_blob(filename[5:])
            except BlobStorageError as exc:
                raise ImageStorageError(
                    "Could not read the image from private cloud storage."
                ) from exc
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = cache_path.with_name(f".{uuid.uuid4().hex}.tmp")
            try:
                temporary.write_bytes(raw)
                temporary.replace(cache_path)
            finally:
                temporary.unlink(missing_ok=True)
        return cache_path

    base = Path(upload_folder).resolve()
    safe_name = Path(filename).name
    if safe_name != filename:
        return None
    candidate = (base / safe_name).resolve()
    if candidate.parent != base or not candidate.is_file():
        return None
    return candidate


def _blob_cache_path(upload_folder: str, filename: str) -> Path | None:
    key = filename[5:] if filename.startswith("blob:") else ""
    if not re.fullmatch(r"wardrobe/[0-9a-f]{32}(?:_thumb)?\.jpg", key):
        return None
    cache_dir = (Path(upload_folder).resolve() / ".blob-cache").resolve()
    candidate = (cache_dir / Path(key).name).resolve()
    if candidate.parent != cache_dir:
        return None
    return candidate


def cleanup_local_upload_files(upload_folder: str, item: Mapping[str, object]) -> None:
    """Remove temporary local copies after a remote upload has been persisted."""
    for field in ("local_image_file", "local_thumb_file"):
        filename = item.get(field)
        if not isinstance(filename, str):
            continue
        path = safe_resolve_upload(upload_folder, filename)
        if path is not None:
            try:
                path.unlink()
            except OSError:
                pass


def delete_item_files(upload_folder: str, item: Mapping[str, object]) -> None:
    """Delete display and thumbnail files belonging to a wardrobe item."""
    remote_keys = []
    for field in ("image_file", "thumb_file"):
        filename = item.get(field)
        if isinstance(filename, str) and filename.startswith("blob:"):
            key = filename[5:]
            if _blob_cache_path(upload_folder, filename) is not None:
                remote_keys.append(key)
    delete_private_blobs(list(dict.fromkeys(remote_keys)))

    for field in ("image_file", "thumb_file", "local_image_file", "local_thumb_file"):
        filename = item.get(field)
        if not isinstance(filename, str):
            continue
        if filename.startswith("blob:"):
            path = _blob_cache_path(upload_folder, filename)
            if path is not None and path.is_file():
                try:
                    path.unlink()
                except OSError:
                    pass
            continue
        path = safe_resolve_upload(upload_folder, filename)
        if path is not None:
            try:
                path.unlink()
            except OSError:
                pass
