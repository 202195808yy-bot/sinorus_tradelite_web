"""N9 — Firebase Cloud Messaging (FCM HTTP v1 API) push notification service.

Supports two authentication modes over HTTPS :443:
1. Direct OAuth2 Bearer token via `FCM_ACCESS_TOKEN` + `FCM_PROJECT_ID` (or `FCM_API_URL`).
2. Google Service Account JSON (`FCM_SERVICE_ACCOUNT_FILE` or `GOOGLE_APPLICATION_CREDENTIALS`)
   with 55-minute OAuth2 access token caching in N7 Redis 7 (`fcm:oauth2:access_token`).

Delivers notifications to all active `accounts.Device` push tokens belonging to the
recipient user (falling back to topic `user_<id>` when no device tokens are registered yet),
and automatically clears stale `UNREGISTERED` / `INVALID_ARGUMENT` tokens from N6 PostgreSQL.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Any

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
FCM_OAUTH_CACHE_KEY = "fcm:oauth2:access_token"
FCM_OAUTH_CACHE_TTL = 3300  # 55 minutes
ANDROID_CHANNEL_ID = "tradelite_realtime"


def get_fcm_endpoint_url() -> str:
    explicit = getattr(settings, "FCM_API_URL", "").strip()
    if explicit:
        return explicit
    project_id = getattr(settings, "FCM_PROJECT_ID", "").strip()
    if project_id:
        return f"https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
    return ""


def get_fcm_access_token() -> str:
    """Resolve an OAuth2 Bearer token for FCM HTTP v1 API."""
    static_token = getattr(settings, "FCM_ACCESS_TOKEN", "").strip()
    if static_token:
        return static_token

    sa_file = getattr(settings, "FCM_SERVICE_ACCOUNT_FILE", "").strip()
    if not sa_file:
        return ""

    cached = cache.get(FCM_OAUTH_CACHE_KEY)
    if cached:
        return str(cached)

    try:
        from google.auth.transport.requests import Request as GoogleAuthRequest
        from google.oauth2 import service_account

        creds = service_account.Credentials.from_service_account_file(sa_file, scopes=[FCM_SCOPE])
        creds.refresh(GoogleAuthRequest())
        if creds.token:
            cache.set(FCM_OAUTH_CACHE_KEY, creds.token, timeout=FCM_OAUTH_CACHE_TTL)
            return str(creds.token)
    except Exception:
        logger.warning("Failed to mint FCM OAuth2 token from service account", exc_info=True)
    return ""


def build_fcm_v1_payload(notification: Any, *, token: str | None = None, topic: str | None = None) -> dict[str, Any]:
    """Build an official FCM HTTP v1 message payload."""
    message: dict[str, Any] = {
        "notification": {
            "title": str(notification.title)[:150],
            "body": str(notification.body)[:500],
        },
        "data": {
            "notification_id": str(notification.id),
            "order_id": str(notification.order_id or ""),
            "ntype": str(notification.ntype or "info"),
        },
        "android": {
            "priority": "HIGH",
            "notification": {
                "channel_id": ANDROID_CHANNEL_ID,
                "sound": "default",
                "visibility": "PUBLIC",
                "notification_priority": "PRIORITY_MAX",
                "default_vibrate_timings": True,
            },
        },
    }
    if token:
        message["token"] = token
    elif topic:
        message["topic"] = topic
    else:
        raise ValueError("Either token or topic must be provided for FCM v1 payload.")
    return {"message": message}


def _post_fcm_v1(endpoint_url: str, access_token: str, payload: dict[str, Any], timeout: float = 5.0) -> tuple[int, str]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint_url,
        data=body,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=utf-8",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace") if exc.fp else str(exc)
        return exc.code, err_body


def send_fcm_notification(notification: Any) -> dict[str, Any]:
    """Send a Notification via N9 FCM HTTP v1 API to all registered user devices."""
    from accounts.models import Device

    endpoint_url = get_fcm_endpoint_url()
    access_token = get_fcm_access_token()
    if not endpoint_url or not access_token:
        return {
            "configured": False,
            "delivered": 0,
            "failed": 0,
            "pruned_tokens": 0,
        }

    devices = list(
        Device.objects.filter(user_id=notification.user_id)
        .exclude(push_token__isnull=True)
        .exclude(push_token="")
        .order_by("-last_seen_at")
    )

    delivered = 0
    failed = 0
    pruned_tokens = 0

    if not devices:
        payload = build_fcm_v1_payload(notification, topic=f"user_{notification.user_id}")
        status_code, resp_body = _post_fcm_v1(endpoint_url, access_token, payload)
        if 200 <= status_code < 300:
            delivered = 1
            logger.info("FCM topic push delivered: notif=%s topic=user_%s status=%s", notification.id, notification.user_id, status_code)
        else:
            failed = 1
            logger.warning("FCM topic push failed: notif=%s topic=user_%s status=%s body=%s", notification.id, notification.user_id, status_code, resp_body[:300])
        return {
            "configured": True,
            "mode": "topic",
            "delivered": delivered,
            "failed": failed,
            "pruned_tokens": 0,
        }

    for device in devices:
        payload = build_fcm_v1_payload(notification, token=device.push_token)
        status_code, resp_body = _post_fcm_v1(endpoint_url, access_token, payload)
        if 200 <= status_code < 300:
            delivered += 1
        else:
            failed += 1
            logger.warning("FCM device push failed: notif=%s device=%s status=%s body=%s", notification.id, device.id, status_code, resp_body[:300])
            if status_code in (400, 404) and ("UNREGISTERED" in resp_body or "INVALID_ARGUMENT" in resp_body or status_code == 404):
                logger.info("Pruning stale FCM push_token on device %s (HTTP %s)", device.id, status_code)
                device.push_token = None
                device.save(update_fields=["push_token"])
                pruned_tokens += 1

    logger.info(
        "FCM device push summary: notif=%s delivered=%s failed=%s pruned=%s",
        notification.id,
        delivered,
        failed,
        pruned_tokens,
    )
    return {
        "configured": True,
        "mode": "device_tokens",
        "delivered": delivered,
        "failed": failed,
        "pruned_tokens": pruned_tokens,
    }
