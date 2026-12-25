import logging
import os
import uuid

from django.conf import settings

logger = logging.getLogger(__name__)


def upload_bytes_to_gcs(
    raw_bytes: bytes,
    folder: str,
    filename: str,
    content_type: str = "application/octet-stream",
    cache_control: str = "public, max-age=604800",
) -> str:
    """Upload bytes to Google Cloud Storage when GCS_BUCKET_NAME is configured.

    Returns the public HTTPS URL on success, or an empty string when GCS is
    not configured or upload fails (allowing callers to fall back gracefully).
    """
    bucket_name = getattr(settings, "GCS_BUCKET_NAME", "").strip()
    if not bucket_name:
        return ""

    clean_name = os.path.basename(filename or "file.bin")
    ext = os.path.splitext(clean_name)[1].lower()[:16]
    clean_folder = folder.strip("/")
    blob_name = f"{clean_folder}/{uuid.uuid4().hex}{ext}" if clean_folder else f"{uuid.uuid4().hex}{ext}"

    try:
        from google.cloud import storage

        client = storage.Client()
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(blob_name)
        if cache_control:
            blob.cache_control = cache_control
        blob.upload_from_string(raw_bytes, content_type=content_type or "application/octet-stream")
        base_url = getattr(settings, "GCS_PUBLIC_BASE_URL", "https://storage.googleapis.com").rstrip("/")
        return f"{base_url}/{bucket_name}/{blob_name}"
    except Exception as exc:
        logger.warning("GCS upload failed for bucket %s (%s): %s", bucket_name, blob_name, exc)
        return ""
