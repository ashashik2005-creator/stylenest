"""Private Vercel Blob operations for persistent user uploads."""

from __future__ import annotations


class BlobStorageError(RuntimeError):
    """Raised when private Blob storage is unavailable or misconfigured."""


def _blob_sdk():
    try:
        from vercel.blob import BlobError, sync
    except ImportError as exc:
        raise BlobStorageError("Vercel Blob support is not installed.") from exc
    return sync, BlobError


def put_private_blob(pathname: str, body: bytes, content_type: str) -> str:
    blob, blob_error = _blob_sdk()
    try:
        result = blob.put_blob(
            pathname,
            body,
            access="private",
            content_type=content_type,
        )
    except blob_error as exc:
        raise BlobStorageError("Could not save the image to private cloud storage.") from exc
    return result.pathname


def get_private_blob(pathname: str) -> bytes:
    blob, blob_error = _blob_sdk()
    try:
        result = blob.get_blob(pathname, access="private")
    except blob_error as exc:
        raise BlobStorageError("Could not read the image from private cloud storage.") from exc
    return result.body


def delete_private_blobs(pathnames: list[str]) -> None:
    if not pathnames:
        return
    blob, blob_error = _blob_sdk()
    try:
        blob.delete_blob(pathnames)
    except blob_error as exc:
        raise BlobStorageError("Could not delete images from private cloud storage.") from exc
