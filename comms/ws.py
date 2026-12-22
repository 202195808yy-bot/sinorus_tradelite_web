"""Pure ASGI WebSocket endpoint (WSS :443 via nginx / Cloud Run) for real-time trade updates.

Endpoint:
    wss://<host>/ws/updates/?token=<JWT_access_token>

Protocol (JSON text frames):
    Client -> Server:
        {"type": "ping"}
        {"type": "subscribe", "order_id": 1}
    Server -> Client:
        {"type": "connected", "user_id": ..., "username": ..., "role": ...}
        {"type": "pong", "ts": ...}
        {"type": "subscribed", "order_id": 1}
        {"type": "new_message", "thread_id": ..., "order_id": ..., "order_number": ..., ...}
        {"type": "notification", "id": ..., "order_id": ..., "ntype": ..., "title": ..., "body": ...}
"""
import asyncio
import json
import logging
import time
from typing import Any
from urllib.parse import parse_qs

from asgiref.sync import sync_to_async

logger = logging.getLogger(__name__)


class WebSocketHub:
    """In-process async connection registry for real-time WSS fan-out."""

    def __init__(self) -> None:
        # user_id -> list of (send_callable, loop, subscribed_order_ids)
        self._connections: dict[int, list[tuple[Any, asyncio.AbstractEventLoop, set[int]]]] = {}

    def register(self, user_id: int, send_fn: Any, loop: asyncio.AbstractEventLoop) -> tuple[Any, asyncio.AbstractEventLoop, set[int]]:
        entry = (send_fn, loop, set())
        self._connections.setdefault(user_id, []).append(entry)
        return entry

    def unregister(self, user_id: int, entry: tuple[Any, asyncio.AbstractEventLoop, set[int]]) -> None:
        conns = self._connections.get(user_id)
        if not conns:
            return
        try:
            conns.remove(entry)
        except ValueError:
            pass
        if not conns:
            self._connections.pop(user_id, None)

    async def send_to_user_async(self, user_id: int, payload: dict[str, Any]) -> int:
        conns = list(self._connections.get(user_id, ()))
        if not conns:
            return 0
        text = json.dumps(payload, ensure_ascii=False, default=str)
        delivered = 0
        for send_fn, _loop, _orders in conns:
            try:
                await send_fn({"type": "websocket.send", "text": text})
                delivered += 1
            except Exception:
                logger.debug("Failed to push WS event to user %s", user_id, exc_info=True)
        return delivered

    def broadcast_to_users_sync(self, user_ids: list[int], payload: dict[str, Any]) -> int:
        """Thread-safe dispatch from sync Django DRF views into active ASGI event loops."""
        if not user_ids:
            return 0
        text = json.dumps(payload, ensure_ascii=False, default=str)
        scheduled = 0
        for uid in set(user_ids):
            for send_fn, loop, _orders in list(self._connections.get(uid, ())):
                if loop.is_closed():
                    continue
                try:
                    asyncio.run_coroutine_threadsafe(
                        send_fn({"type": "websocket.send", "text": text}),
                        loop,
                    )
                    scheduled += 1
                except Exception:
                    logger.debug("Failed scheduling WS event for user %s", uid, exc_info=True)
        return scheduled


ws_hub = WebSocketHub()


async def _authenticate_jwt(token_str: str):
    """Validate SimpleJWT access token and return active User or None (native Django 5 async ORM)."""
    if not token_str:
        return None
    try:
        from django.contrib.auth import get_user_model
        from rest_framework_simplejwt.tokens import AccessToken

        validated = AccessToken(token_str)
        user_id = validated.get("user_id")
        if not user_id:
            return None
        User = get_user_model()
        return await User.objects.select_related("role").filter(pk=user_id, is_active=True).afirst()
    except Exception:
        return None


def _extract_token(scope: dict[str, Any]) -> str:
    # 1) Query string ?token=<jwt>
    qs_bytes = scope.get("query_string", b"")
    if qs_bytes:
        qs = parse_qs(qs_bytes.decode("utf-8", errors="ignore"))
        tok = (qs.get("token") or [""])[0].strip()
        if tok:
            return tok
    # 2) Authorization: Bearer <jwt> header
    for key, val in scope.get("headers", []):
        if key.lower() == b"authorization":
            header_val = val.decode("utf-8", errors="ignore").strip()
            if header_val.lower().startswith("bearer "):
                return header_val[7:].strip()
    return ""


def broadcast_new_message(msg: Any) -> int:
    """Broadcast newly created Message to all thread participants currently online via WSS."""
    try:
        thread = msg.thread
        participant_ids = list(thread.participants.values_list("pk", flat=True))
        if msg.sender_id and msg.sender_id not in participant_ids:
            participant_ids.append(msg.sender_id)
        payload = {
            "type": "new_message",
            "id": msg.pk,
            "thread_id": thread.pk,
            "order_id": thread.order_id,
            "order_number": getattr(thread.order, "number", ""),
            "sender_id": msg.sender_id,
            "sender_name": getattr(msg.sender, "full_name", "") or getattr(msg.sender, "username", ""),
            "body_original": msg.body_original,
            "body_translated": msg.body_translated,
            "src_lang": msg.src_lang,
            "dst_lang": msg.dst_lang,
            "created_at": msg.created_at.isoformat() if getattr(msg, "created_at", None) else "",
        }
        return ws_hub.broadcast_to_users_sync(participant_ids, payload)
    except Exception:
        logger.debug("broadcast_new_message skipped", exc_info=True)
        return 0


async def websocket_application(scope: dict[str, Any], receive: Any, send: Any) -> None:
    """Pure ASGI WebSocket handler mounted at /ws/updates/."""
    path = scope.get("path", "")
    if path not in ("/ws/updates/", "/ws/updates"):
        await send({"type": "websocket.close", "code": 4404})
        return

    token = _extract_token(scope)
    user = await _authenticate_jwt(token)
    if user is None:
        await send({"type": "websocket.close", "code": 4401})
        return

    await send({"type": "websocket.accept"})
    loop = asyncio.get_running_loop()
    entry = ws_hub.register(user.pk, send, loop)

    try:
        await send(
            {
                "type": "websocket.send",
                "text": json.dumps(
                    {
                        "type": "connected",
                        "user_id": user.pk,
                        "username": user.username,
                        "role": getattr(getattr(user, "role", None), "code", ""),
                        "ts": int(time.time()),
                    },
                    ensure_ascii=False,
                ),
            }
        )

        while True:
            event = await receive()
            ev_type = event.get("type")
            if ev_type == "websocket.disconnect":
                break
            if ev_type != "websocket.receive":
                continue
            raw = event.get("text") or ""
            if not raw:
                continue
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await send(
                    {
                        "type": "websocket.send",
                        "text": json.dumps({"type": "error", "detail": "invalid_json"}),
                    }
                )
                continue

            msg_type = data.get("type")
            if msg_type == "ping":
                await send(
                    {
                        "type": "websocket.send",
                        "text": json.dumps({"type": "pong", "ts": int(time.time())}),
                    }
                )
            elif msg_type == "subscribe":
                order_id = data.get("order_id")
                if isinstance(order_id, int):
                    entry[2].add(order_id)
                await send(
                    {
                        "type": "websocket.send",
                        "text": json.dumps({"type": "subscribed", "order_id": order_id}),
                    }
                )
    finally:
        ws_hub.unregister(user.pk, entry)
