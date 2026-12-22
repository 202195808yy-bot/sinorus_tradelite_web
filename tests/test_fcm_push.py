"""Automated tests for N9 — Firebase Cloud Messaging (FCM HTTP v1) push service."""
from __future__ import annotations

from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import Company, Device, Role, User
from comms.fcm import ANDROID_CHANNEL_ID, build_fcm_v1_payload, send_fcm_notification
from comms.models import Notification
from comms.tasks import dispatch_push_notification_async


class FcmPushServiceTests(TestCase):
    def setUp(self):
        self.role, _ = Role.objects.get_or_create(
            code="buyer",
            defaults={"name_ru": "Покупатель", "name_cn": "采购商"},
        )
        self.company = Company.objects.create(
            name_ru="ООО ИмпортТест",
            name_cn="进口测试公司",
            country="RU",
            inn="7702000099",
        )
        self.user = User.objects.create_user(
            username="fcm_buyer",
            password="Password123!",
            role=self.role,
            company=self.company,
            full_name="Alexey Volkov",
        )
        self.other_user = User.objects.create_user(
            username="fcm_supplier",
            password="Password123!",
            role=self.role,
            company=self.company,
            full_name="Chen Lin",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_register_and_unregister_device_push_token_is_idempotent(self):
        token = "fcm_token_android_device_001"
        resp1 = self.client.post(
            "/api/v1/devices/register-token/",
            {"push_token": token, "platform": "android", "os_version": "Android 14", "app_version": "1.0.0"},
            format="json",
        )
        self.assertEqual(resp1.status_code, 201)
        self.assertEqual(resp1.data["push_token"], token)

        # Re-registering the same token refreshes without UniqueConstraint failure
        resp2 = self.client.post(
            "/api/v1/devices/register-token/",
            {"push_token": token, "platform": "android", "os_version": "Android 15", "app_version": "1.1.0"},
            format="json",
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(Device.objects.filter(push_token=token).count(), 1)
        self.assertEqual(Device.objects.get(push_token=token).app_version, "1.1.0")

        # Unregistering clears push_token on logout
        resp3 = self.client.post(
            "/api/v1/devices/unregister-token/",
            {"push_token": token},
            format="json",
        )
        self.assertEqual(resp3.status_code, 200)
        self.assertEqual(resp3.data["cleared"], 1)
        self.assertFalse(Device.objects.filter(push_token=token).exists())

    @override_settings(FCM_PROJECT_ID="sinorus-tradelite-prod", FCM_ACCESS_TOKEN="ya29.test-token")
    def test_fcm_v1_fanout_and_stale_token_pruning(self):
        dev_ok = Device.objects.create(user=self.user, platform="android", push_token="valid_token_abc")
        dev_stale = Device.objects.create(user=self.user, platform="android", push_token="stale_token_xyz")
        notif = Notification.objects.create(
            user=self.user,
            ntype="new_message",
            title="New message on TR-2026-001",
            body="Supplier confirmed dispatch",
        )

        payload = build_fcm_v1_payload(notif, token=dev_ok.push_token)
        self.assertEqual(payload["message"]["token"], "valid_token_abc")
        self.assertEqual(payload["message"]["android"]["priority"], "HIGH")
        self.assertEqual(payload["message"]["android"]["notification"]["channel_id"], ANDROID_CHANNEL_ID)

        def fake_post(endpoint, access_token, body, timeout=5.0):
            self.assertTrue(endpoint.endswith("/v1/projects/sinorus-tradelite-prod/messages:send"))
            self.assertEqual(access_token, "ya29.test-token")
            if body["message"]["token"] == "stale_token_xyz":
                return 404, '{"error": {"status": "NOT_FOUND", "details": [{"errorCode": "UNREGISTERED"}]}}'
            return 200, '{"name": "projects/sinorus-tradelite-prod/messages/12345"}'

        with patch("comms.fcm._post_fcm_v1", side_effect=fake_post):
            res = dispatch_push_notification_async.delay(notif.id).get()

        self.assertEqual(res["status"], "sent")
        self.assertTrue(res["fcm_sent"])
        self.assertEqual(res["fcm_delivered"], 1)
        self.assertEqual(res["fcm_pruned_tokens"], 1)

        dev_ok.refresh_from_db()
        dev_stale.refresh_from_db()
        self.assertEqual(dev_ok.push_token, "valid_token_abc")
        self.assertIsNone(dev_stale.push_token)

    @override_settings(FCM_PROJECT_ID="sinorus-tradelite-prod", FCM_ACCESS_TOKEN="ya29.test-token")
    def test_fcm_falls_back_to_user_topic_when_no_device_tokens(self):
        notif = Notification.objects.create(
            user=self.other_user,
            ntype="order_status",
            title="Order shipped",
            body="Customs clearance started",
        )
        with patch("comms.fcm._post_fcm_v1", return_value=(200, '{"name": "ok"}')) as mock_post:
            res = send_fcm_notification(notif)

        self.assertTrue(res["configured"])
        self.assertEqual(res["mode"], "topic")
        self.assertEqual(res["delivered"], 1)
        sent_payload = mock_post.call_args[0][2]
        self.assertEqual(sent_payload["message"]["topic"], f"user_{self.other_user.id}")
