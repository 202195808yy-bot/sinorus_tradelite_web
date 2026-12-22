"""Celery async tasks for PDF trade document generation (N5 -> N6 / N8 GCS).

Generates a self-contained PDF 1.4 commercial document (Invoice / Packing List /
Contract summary) without external binary dependencies, computes its SHA-256
hash, uploads to Google Cloud Storage (N8) when `GCS_BUCKET_NAME` is configured
(or saves to local media storage), and persists the `Document` row idempotently
against the `uq_doc_order_type_hash` unique constraint.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from typing import Any

from django.conf import settings
from django.core.files.base import ContentFile

from sinorus_tradelite.celery import shared_task

logger = logging.getLogger(__name__)


def _pdf_escape(text: str) -> str:
    """Escape ASCII text for a PDF literal string."""
    safe = text.encode("ascii", errors="replace").decode("ascii")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_order_summary_pdf_bytes(order: Any, doc_type_code: str = "INV") -> bytes:
    """Render a valid minimal PDF 1.4 trade document for an Order."""
    lines = [
        f"SinoRus TradeLite - Commercial Document ({doc_type_code})",
        f"Order Number: {order.number}",
        f"Status: {order.status}",
        f"Buyer Company: {getattr(order.buyer_company, 'name_ru', '') or getattr(order.buyer_company, 'name_cn', '')}",
        f"Supplier Company: {getattr(order.supplier_company, 'name_ru', '') or getattr(order.supplier_company, 'name_cn', '')}",
        f"Total Amount: {order.total_amount} {order.currency}",
        f"Order Version: v{order.version}",
    ]

    content_ops = ["BT", "/F1 12 Tf", "50 760 Td", "18 TL"]
    for idx, line in enumerate(lines):
        escaped = _pdf_escape(line)
        if idx == 0:
            content_ops.append(f"({escaped}) Tj")
        else:
            content_ops.append(f"T* ({escaped}) Tj")
    content_ops.append("ET")
    stream_bytes = "\n".join(content_ops).encode("ascii")

    objects: list[bytes] = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n"
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\n"
            b"endobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        (
            f"5 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream\nendobj\n"
        ),
    ]

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    trailer = (
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n"
    ).encode("ascii")
    out.extend(trailer)
    return bytes(out)


def _upload_pdf_to_gcs_if_configured(blob_name: str, pdf_bytes: bytes) -> str:
    """Upload PDF bytes to N8 Google Cloud Storage if GCS_BUCKET_NAME is set."""
    bucket_name = getattr(settings, "GCS_BUCKET_NAME", "").strip()
    if not bucket_name:
        return ""
    try:
        from google.cloud import storage

        client = storage.Client()
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(blob_name)
        blob.upload_from_string(pdf_bytes, content_type="application/pdf")
        base_url = getattr(settings, "GCS_PUBLIC_BASE_URL", "https://storage.googleapis.com").rstrip("/")
        return f"{base_url}/{bucket_name}/{blob_name}"
    except Exception:
        logger.warning("GCS upload failed for %s; falling back to local media", blob_name, exc_info=True)
        return ""


@shared_task(
    name="documents.tasks.generate_order_pdf_document_async",
    queue="documents",
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=3,
)
def generate_order_pdf_document_async(
    order_id: int,
    doc_type_code: str = "INV",
    requested_by_id: int | None = None,
) -> dict[str, Any]:
    """Generate and persist a PDF trade document for an Order idempotently."""
    from accounts.models import User
    from orders.models import Order
    from .models import Document, DocumentType

    order = (
        Order.objects.select_related("buyer", "supplier", "buyer_company", "supplier_company")
        .filter(pk=order_id)
        .first()
    )
    if order is None:
        return {"status": "order_not_found", "order_id": order_id}

    doc_type, _ = DocumentType.objects.get_or_create(
        code=doc_type_code,
        defaults={
            "name_ru": f"Документ {doc_type_code}",
            "name_cn": f"单据 {doc_type_code}",
            "is_required": True,
        },
    )

    pdf_bytes = build_order_summary_pdf_bytes(order, doc_type_code=doc_type.code)
    file_hash = hashlib.sha256(pdf_bytes).hexdigest()

    existing = Document.objects.filter(
        order=order,
        doc_type=doc_type,
        file_hash=file_hash,
    ).first()
    if existing is not None:
        return {
            "status": "exists_idempotent",
            "document_id": existing.id,
            "order_id": order.id,
            "doc_type": doc_type.code,
            "file_hash": file_hash,
            "size_kb": existing.size_kb,
        }

    uploader = User.objects.filter(pk=requested_by_id).first() if requested_by_id else order.supplier
    if uploader is None:
        uploader = order.buyer

    filename = f"{order.number}_{doc_type.code}_{file_hash[:10]}.pdf"
    blob_name = f"trade_docs/{datetime.now(timezone.utc).strftime('%Y/%m')}/{filename}"
    gcs_url = _upload_pdf_to_gcs_if_configured(blob_name, pdf_bytes)

    size_kb = max(1, (len(pdf_bytes) + 1023) // 1024)
    doc = Document(
        order=order,
        doc_type=doc_type,
        file_url=gcs_url,
        file_hash=file_hash,
        size_kb=size_kb,
        status="uploaded",
        uploaded_by=uploader,
    )
    if not gcs_url:
        doc.file.save(filename, ContentFile(pdf_bytes), save=False)
    doc.save()

    return {
        "status": "generated",
        "document_id": doc.id,
        "order_id": order.id,
        "doc_type": doc_type.code,
        "file_hash": file_hash,
        "size_kb": size_kb,
        "storage": "gcs" if gcs_url else "media",
    }
