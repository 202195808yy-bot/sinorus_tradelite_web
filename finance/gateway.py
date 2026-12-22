"""N11 — Payment Gateway HTTPS Webhook & HMAC-SHA256 verification (PCI-DSS).

Handles inbound payment status callbacks from external cross-border payment
gateways, enforces HMAC-SHA256 signature verification, guarantees idempotency
per `event_id` via N7 Redis/Django cache, updates `Payment` & `OrderStage`
(`SETTLED`), records `AuditLog`, and triggers N10 1C ERP + N9 FCM notifications.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

logger = logging.getLogger(__name__)

WEBHOOK_EVENT_TTL_SECONDS = 86400  # 24h idempotency window

_STATUS_MAP = {
    "confirmed": "confirmed",
    "succeeded": "confirmed",
    "paid": "confirmed",
    "captured": "confirmed",
    "partial": "partial",
    "partially_paid": "partial",
    "disputed": "disputed",
    "failed": "disputed",
    "chargeback": "disputed",
    "cancelled": "cancelled",
    "canceled": "cancelled",
    "refunded": "cancelled",
}


def compute_webhook_signature(raw_body: bytes, secret: str) -> str:
    """Compute hex-encoded HMAC-SHA256 signature for a raw webhook request body."""
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def verify_webhook_signature(raw_body: bytes, signature_header: str, secret: str | None = None) -> bool:
    """Verify `X-Payment-Signature` header (`sha256=<hex>` or `<hex>`) in constant time."""
    resolved_secret = (secret if secret is not None else getattr(settings, "PAYMENT_GATEWAY_WEBHOOK_SECRET", "")).strip()
    if not resolved_secret or not signature_header:
        return False

    provided = signature_header.strip()
    if provided.lower().startswith("sha256="):
        provided = provided.split("=", 1)[1].strip()
    if not provided:
        return False

    expected = compute_webhook_signature(raw_body, resolved_secret)
    return hmac.compare_digest(expected.lower(), provided.lower())


def _auto_complete_settled_stage(order) -> bool:
    """Complete the SETTLED stage & Order if all prior stages are already completed."""
    settled_stage = order.stages.filter(stage_code="SETTLED").first()
    if settled_stage and settled_stage.status != "completed":
        has_uncompleted_prev = order.stages.exclude(pk=settled_stage.pk).exclude(status="completed").exists()
        if not has_uncompleted_prev:
            settled_stage.status = "completed"
            settled_stage.actual_date = timezone.localdate()
            settled_stage.version += 1
            settled_stage.save(update_fields=["status", "actual_date", "version", "updated_at"])
            order.status = "completed"
            order.version += 1
            order.save(update_fields=["status", "version", "updated_at"])
            return True
    return False


def process_gateway_webhook(payload: dict[str, Any], *, ip_address: str | None = None) -> tuple[dict[str, Any], int]:
    """Idempotently process a verified payment gateway callback payload."""
    from admin_panel.models import AuditLog
    from comms.models import Notification
    from comms.tasks import dispatch_push_notification_async
    from sinorus_tradelite.celery import enqueue_task
    from .models import Payment
    from .tasks import sync_payment_to_1c_async

    event_id = str(payload.get("event_id") or "").strip()
    if event_id:
        idem_key = f"payment:webhook:{event_id}"
        if not cache.add(idem_key, "1", timeout=WEBHOOK_EVENT_TTL_SECONDS):
            return {"status": "duplicate_ignored", "event_id": event_id}, 200

    payment_number = str(payload.get("payment_number") or payload.get("number") or "").strip()
    payment_id = payload.get("payment_id")
    raw_status = str(payload.get("status") or "").strip().lower()
    mapped_status = _STATUS_MAP.get(raw_status)
    if not mapped_status:
        return {"detail": f"Unsupported payment status: {raw_status}"}, 400

    qs = Payment.objects.select_related("order", "order__buyer", "order__supplier")
    payment = qs.filter(number=payment_number).first() if payment_number else None
    if payment is None and payment_id is not None:
        payment = qs.filter(pk=payment_id).first()
    if payment is None:
        return {"detail": "Payment record not found."}, 404

    bank_ref = str(payload.get("bank_ref") or payload.get("transaction_id") or "").strip()[:64]
    raw_paid_at = payload.get("paid_at")
    parsed_paid_at = parse_datetime(str(raw_paid_at)) if raw_paid_at else None

    order_completed = False
    with transaction.atomic():
        payment.status = mapped_status
        if bank_ref:
            payment.bank_ref = bank_ref
        if mapped_status == "confirmed":
            payment.paid_at = parsed_paid_at or payment.paid_at or timezone.now()
        payment.version += 1
        payment.save()

        if mapped_status == "confirmed":
            order_completed = _auto_complete_settled_stage(payment.order)

        AuditLog.objects.create(
            actor=None,
            action="payment_gateway_webhook",
            target_model="Payment",
            target_id=payment.id,
            ip_address=ip_address,
            details={
                "event_id": event_id,
                "payment_number": payment.number,
                "status": mapped_status,
                "bank_ref": payment.bank_ref,
                "order_completed": order_completed,
            },
        )

    if mapped_status == "confirmed":
        enqueue_task(sync_payment_to_1c_async, payment.id)
        for recipient in (payment.order.buyer, payment.order.supplier):
            notif = Notification.objects.create(
                user=recipient,
                order=payment.order,
                ntype="payment_confirmed",
                title=f"Оплата подтверждена / 付款已确认 ({payment.number})",
                body=f"Заказ {payment.order.number}: {payment.amount} {payment.currency} (ref: {payment.bank_ref or 'N/A'})",
            )
            enqueue_task(dispatch_push_notification_async, notif.id)

    return {
        "status": "processed",
        "event_id": event_id,
        "payment_id": payment.id,
        "payment_number": payment.number,
        "payment_status": payment.status,
        "bank_ref": payment.bank_ref,
        "order_completed": order_completed,
    }, 200
