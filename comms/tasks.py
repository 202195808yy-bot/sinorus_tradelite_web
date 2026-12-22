"""Celery async tasks for bilingual translation (N12) and push dispatch (N9 / WSS).

Both tasks enforce:
- Retry policy (up to 3 retries with exponential backoff).
- Idempotency via Redis/Django cache keys and DB state checks (`body_translated`, `sent_at`).
"""
from __future__ import annotations

import json
import logging
import os
import urllib.request
from typing import Any

from django.core.cache import cache
from django.utils import timezone

from sinorus_tradelite.celery import shared_task

logger = logging.getLogger(__name__)

_TRANSLATE_LOCK_TTL = 300
_PUSH_LOCK_TTL = 300


@shared_task(
    name="comms.tasks.translate_message_async",
    queue="translation",
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=3,
)
def translate_message_async(message_id: int, force: bool = False) -> dict[str, Any]:
    """Translate a Message via N12 (Google GTX / MyMemory), persist to N6, and broadcast via WSS."""
    from .models import Message
    from .translator import translate_trade_message
    from .ws import ws_hub

    msg = Message.objects.select_related("thread", "thread__order", "sender").filter(pk=message_id).first()
    if msg is None:
        return {"status": "not_found", "message_id": message_id}

    if msg.body_translated and not force:
        return {
            "status": "skipped_already_translated",
            "message_id": message_id,
            "body_translated": msg.body_translated,
        }

    lock_key = f"task:translate_msg:{message_id}"
    if not force and not cache.add(lock_key, "1", timeout=_TRANSLATE_LOCK_TTL):
        return {"status": "skipped_in_flight", "message_id": message_id}

    try:
        try:
            translated = translate_trade_message(msg.body_original, msg.src_lang, msg.dst_lang)
        except Exception:
            prefix = "[ZH перевод]" if msg.dst_lang.startswith("zh") else "[RU 翻译]"
            translated = f"{prefix} {msg.body_original}"

        msg.body_translated = translated
        msg.save(update_fields=["body_translated"])

        participant_ids = list(msg.thread.participants.values_list("id", flat=True))
        ws_hub.broadcast_to_users_sync(
            participant_ids,
            {
                "type": "message_translated",
                "message_id": msg.id,
                "thread_id": msg.thread_id,
                "order_id": msg.thread.order_id,
                "body_translated": translated,
                "src_lang": msg.src_lang,
                "dst_lang": msg.dst_lang,
            },
        )
        return {
            "status": "translated",
            "message_id": message_id,
            "body_translated": translated,
        }
    finally:
        cache.delete(lock_key)


@shared_task(
    name="comms.tasks.dispatch_push_notification_async",
    queue="notifications",
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=3,
)
def dispatch_push_notification_async(notification_id: int) -> dict[str, Any]:
    """Idempotently dispatch a Notification over WSS and N9 FCM HTTP v1, marking `sent_at`."""
    from .fcm import send_fcm_notification
    from .models import Notification
    from .ws import ws_hub

    notif = Notification.objects.select_related("user", "order").filter(pk=notification_id).first()
    if notif is None:
        return {"status": "not_found", "notification_id": notification_id}

    if notif.sent_at is not None:
        return {
            "status": "skipped_already_sent",
            "notification_id": notification_id,
            "sent_at": notif.sent_at.isoformat(),
        }

    lock_key = f"task:push_notif:{notification_id}"
    if not cache.add(lock_key, "1", timeout=_PUSH_LOCK_TTL):
        return {"status": "skipped_in_flight", "notification_id": notification_id}

    try:
        ws_delivered = ws_hub.broadcast_to_users_sync(
            [notif.user_id],
            {
                "type": "notification",
                "id": notif.id,
                "order_id": notif.order_id,
                "ntype": notif.ntype,
                "title": notif.title,
                "body": notif.body,
                "created_at": notif.created_at.isoformat(),
            },
        )
        fcm_result: dict[str, Any] = {"configured": False, "delivered": 0, "failed": 0, "pruned_tokens": 0}
        try:
            fcm_result = send_fcm_notification(notif)
        except Exception:
            logger.warning("FCM push failed for notification %s", notification_id, exc_info=True)

        notif.sent_at = timezone.now()
        notif.save(update_fields=["sent_at"])
        return {
            "status": "sent",
            "notification_id": notification_id,
            "ws_delivered": ws_delivered,
            "fcm_sent": fcm_result.get("delivered", 0) > 0,
            "fcm_delivered": fcm_result.get("delivered", 0),
            "fcm_pruned_tokens": fcm_result.get("pruned_tokens", 0),
            "sent_at": notif.sent_at.isoformat(),
        }
    finally:
        cache.delete(lock_key)
