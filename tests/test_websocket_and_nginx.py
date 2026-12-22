"""Tests for N3 nginx TLS 1.3 + WSS configuration and N4 ASGI WebSocket endpoint (/ws/updates/)."""
import asyncio
import json
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TransactionTestCase
from rest_framework_simplejwt.tokens import AccessToken

from comms.ws import ws_hub
from sinorus_tradelite.asgi import application

BASE_DIR = Path(__file__).resolve().parent.parent


class NginxAndDockerConfigTests(SimpleTestCase):
    def test_nginx_and_docker_compose_support_tls13_and_wss(self):
        nginx_conf = (BASE_DIR / "docker" / "nginx" / "nginx.conf").read_text(encoding="utf-8")
        compose = (BASE_DIR / "docker-compose.yml").read_text(encoding="utf-8")

        self.assertIn("listen 443 ssl;", nginx_conf)
        self.assertIn("TLSv1.3", nginx_conf)
        self.assertIn("location /ws/", nginx_conf)
        self.assertIn("proxy_set_header Upgrade $http_upgrade;", nginx_conf)
        self.assertIn("server web:8000;", nginx_conf)

        self.assertIn("nginx:", compose)
        self.assertIn('"443:443"', compose)
        self.assertIn("docker/nginx/nginx.conf", compose)

    def test_websocket_rejects_unauthenticated_client(self):
        async def run():
            sent = []

            async def receive():
                return {"type": "websocket.connect"}

            async def send(event):
                sent.append(event)

            scope = {
                "type": "websocket",
                "path": "/ws/updates/",
                "query_string": b"",
                "headers": [],
            }
            await application(scope, receive, send)
            return sent

        events = asyncio.run(run())
        self.assertEqual(events, [{"type": "websocket.close", "code": 4401}])


class WebSocketJwtLiveFlowTests(TransactionTestCase):
    def test_websocket_jwt_connect_ping_subscribe_and_push(self):
        User = get_user_model()
        user = User.objects.create_user(username="ws_buyer_test", password="Password123!")
        token = str(AccessToken.for_user(user))

        async def run():
            sent = []
            inbox = asyncio.Queue()
            await inbox.put({"type": "websocket.receive", "text": json.dumps({"type": "ping"})})
            await inbox.put({"type": "websocket.receive", "text": json.dumps({"type": "subscribe", "order_id": 42})})

            async def receive():
                return await inbox.get()

            async def send(event):
                sent.append(event)
                if event.get("type") == "websocket.send":
                    data = json.loads(event["text"])
                    if data.get("type") == "subscribed":
                        await ws_hub.send_to_user_async(
                            user.pk,
                            {
                                "type": "new_message",
                                "order_id": 42,
                                "body_original": "Привет",
                                "body_translated": "你好",
                            },
                        )
                        await inbox.put({"type": "websocket.disconnect", "code": 1000})

            scope = {
                "type": "websocket",
                "path": "/ws/updates/",
                "query_string": f"token={token}".encode("utf-8"),
                "headers": [],
            }
            await application(scope, receive, send)
            return sent

        events = asyncio.run(run())
        self.assertEqual(events[0], {"type": "websocket.accept"})
        payloads = [json.loads(e["text"]) for e in events if e.get("type") == "websocket.send"]
        self.assertEqual([p["type"] for p in payloads], ["connected", "pong", "subscribed", "new_message"])
        self.assertEqual(payloads[0]["username"], "ws_buyer_test")
        self.assertEqual(payloads[2]["order_id"], 42)
        self.assertEqual(payloads[3]["body_translated"], "你好")
