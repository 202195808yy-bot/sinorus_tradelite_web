"""Automated tests for N10 (1C:Enterprise ERP) and N11 (Payment Gateway Webhook)."""
from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import Company, Role, User
from admin_panel.models import AuditLog
from comms.models import Notification
from finance.erp_1c import build_1c_order_payload, push_order_to_1c
from finance.gateway import compute_webhook_signature
from finance.models import Payment
from orders.models import Order, OrderStage
from procurement.models import Offer, Request


class Erp1CAndPaymentGatewayTests(TestCase):
    def setUp(self):
        cache.clear()
        self.buyer_role, _ = Role.objects.get_or_create(
            code="buyer", defaults={"name_ru": "Покупатель", "name_cn": "采购商"}
        )
        self.supplier_role, _ = Role.objects.get_or_create(
            code="supplier", defaults={"name_ru": "Поставщик", "name_cn": "供应商"}
        )
        self.finance_role, _ = Role.objects.get_or_create(
            code="finance", defaults={"name_ru": "Финансист", "name_cn": "财务专员"}
        )
        self.buyer_co = Company.objects.create(
            name_ru="ООО ВостокТрейд", name_cn="东方贸易公司", country="RU", inn="7703000101"
        )
        self.supplier_co = Company.objects.create(
            name_ru="Guangzhou Tech Export", name_cn="广州科技出口", country="CN", inn="914401000101"
        )
        self.buyer = User.objects.create_user(
            username="buyer_n10", password="Password123!", role=self.buyer_role, company=self.buyer_co, full_name="Dmitry"
        )
        self.supplier = User.objects.create_user(
            username="supplier_n10", password="Password123!", role=self.supplier_role, company=self.supplier_co, full_name="Wang"
        )
        self.finance_user = User.objects.create_user(
            username="finance_n10", password="Password123!", role=self.finance_role, company=self.buyer_co, full_name="Elena"
        )
        self.req = Request.objects.create(
            number="RFQ-2026-N10",
            buyer=self.buyer,
            company=self.buyer_co,
            title="Industrial PLC Controllers",
            category_code="ELECTRONICS",
            qty=Decimal("20.000"),
            status="confirmed",
        )
        self.offer = Offer.objects.create(
            request=self.req,
            supplier=self.supplier,
            supplier_company=self.supplier_co,
            price=Decimal("1200.00"),
            currency="CNY",
            moq=Decimal("10.000"),
            lead_days=10,
            valid_until=date.today() + timedelta(days=30),
            status="accepted",
        )
        self.order = Order.objects.create(
            number="TR-2026-N1011",
            request=self.req,
            offer=self.offer,
            buyer=self.buyer,
            supplier=self.supplier,
            buyer_company=self.buyer_co,
            supplier_company=self.supplier_co,
            total_amount=Decimal("24000.00"),
            currency="CNY",
            status="delivered",
        )
        OrderStage.objects.create(
            order=self.order, stage_code="DELIVERED", planned_date=date.today(), status="completed"
        )
        OrderStage.objects.create(
            order=self.order, stage_code="SETTLED", planned_date=date.today(), status="pending"
        )
        self.payment = Payment.objects.create(
            order=self.order,
            number="PAY-2026-N11",
            amount=Decimal("24000.00"),
            currency="CNY",
            method="bank_transfer",
            status="pending",
        )
        self.client = APIClient()

    def test_erp_1c_sync_rbac_and_payload_generation(self):
        # Buyer cannot trigger 1C ERP sync
        self.client.force_authenticate(user=self.buyer)
        resp_forbidden = self.client.post("/api/v1/erp/1c/sync-order/", {"order_id": self.order.id}, format="json")
        self.assertEqual(resp_forbidden.status_code, 403)

        # Finance can trigger 1C ERP sync (payload_ready when ERP_1C_BASE_URL is empty)
        self.client.force_authenticate(user=self.finance_user)
        resp = self.client.post("/api/v1/erp/1c/sync-order/", {"order_id": self.order.id}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], "payload_ready")
        self.assertEqual(resp.data["payload"]["buyer"]["inn"], "7703000101")
        self.assertEqual(resp.data["payload"]["order"]["number"], "TR-2026-N1011")
        self.assertTrue(AuditLog.objects.filter(action="erp_1c_sync_order", target_id=self.order.id).exists())

    @override_settings(ERP_1C_BASE_URL="1c-erp.internal/base", ERP_1C_API_TOKEN="secret-1c-token")
    def test_erp_1c_live_push_calls_rest_endpoint(self):
        payload = build_1c_order_payload(self.order)
        self.assertEqual(payload["reconciliation"]["pending_total"], "24000.00")

        with patch("finance.erp_1c._post_json_to_1c", return_value=(200, '{"ok": true}')) as mock_post:
            res = push_order_to_1c(self.order, actor=self.finance_user)

        self.assertTrue(res["configured"])
        self.assertEqual(res["status"], "synced")
        self.assertEqual(mock_post.call_count, 1)
        self.assertEqual(mock_post.call_args[0][0], "hs/tradelite/orders")

    @override_settings(PAYMENT_GATEWAY_WEBHOOK_SECRET="test-pci-webhook-secret")
    def test_payment_gateway_webhook_hmac_verification_settlement_and_idempotency(self):
        body_dict = {
            "event_id": "evt_pay_2026_001",
            "payment_number": "PAY-2026-N11",
            "status": "succeeded",
            "bank_ref": "SWIFT-2026-998877",
        }
        raw_body = json.dumps(body_dict).encode("utf-8")

        # 1. Missing or invalid signature must be rejected with 403
        bad_resp = self.client.post(
            "/api/v1/payments/webhook/",
            data=raw_body,
            content_type="application/json",
            HTTP_X_PAYMENT_SIGNATURE="sha256=deadbeef",
        )
        self.assertEqual(bad_resp.status_code, 403)

        # 2. Valid HMAC-SHA256 signature confirms payment, completes SETTLED stage & order, logs AuditLog + Notifications
        sig = "sha256=" + compute_webhook_signature(raw_body, "test-pci-webhook-secret")
        ok_resp = self.client.post(
            "/api/v1/payments/webhook/",
            data=raw_body,
            content_type="application/json",
            HTTP_X_PAYMENT_SIGNATURE=sig,
        )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertEqual(ok_resp.data["status"], "processed")
        self.assertEqual(ok_resp.data["payment_status"], "confirmed")
        self.assertTrue(ok_resp.data["order_completed"])

        self.payment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.payment.status, "confirmed")
        self.assertEqual(self.payment.bank_ref, "SWIFT-2026-998877")
        self.assertIsNotNone(self.payment.paid_at)
        self.assertEqual(self.order.status, "completed")
        self.assertTrue(AuditLog.objects.filter(action="payment_gateway_webhook", target_id=self.payment.id).exists())
        self.assertEqual(Notification.objects.filter(order=self.order, ntype="payment_confirmed").count(), 2)

        # 3. Duplicate webhook replay with same event_id is ignored idempotently
        replay_resp = self.client.post(
            "/api/v1/payments/webhook/",
            data=raw_body,
            content_type="application/json",
            HTTP_X_PAYMENT_SIGNATURE=sig,
        )
        self.assertEqual(replay_resp.status_code, 200)
        self.assertEqual(replay_resp.data["status"], "duplicate_ignored")
        self.assertEqual(Notification.objects.filter(order=self.order, ntype="payment_confirmed").count(), 2)

    def test_two_step_b2b_payment_flow_buyer_submits_supplier_finance_confirms(self):
        supplier_finance = User.objects.create_user(
            username="finance_supplier_n11",
            password="Password123!",
            role=self.finance_role,
            company=self.supplier_co,
            full_name="Zhou Min",
        )

        # 1. Buyer finance CANNOT directly confirm receipt (separation of duties)
        self.client.force_authenticate(user=self.finance_user)
        resp_self_confirm = self.client.post(
            f"/api/v1/payments/{self.payment.id}/confirm/",
            {"bank_ref": "CIPS-20261216-90421"},
            format="json",
        )
        self.assertEqual(resp_self_confirm.status_code, 403)

        # 2. Buyer (or buyer finance) submits payment proof -> status becomes "submitted"
        resp_submit = self.client.post(
            f"/api/v1/payments/{self.payment.id}/submit-payment/",
            {"bank_ref": "CIPS-20261216-90421"},
            format="json",
        )
        self.assertEqual(resp_submit.status_code, 200)
        self.assertEqual(resp_submit.data["status"], "submitted")
        self.assertEqual(resp_submit.data["bank_ref"], "CIPS-20261216-90421")
        self.assertTrue(Notification.objects.filter(user=supplier_finance, ntype="payment_submitted").exists())

        # 3. Supplier finance confirms receipt -> status becomes "confirmed" & order completes
        self.client.force_authenticate(user=supplier_finance)
        resp_confirm = self.client.post(
            f"/api/v1/payments/{self.payment.id}/confirm/",
            {},
            format="json",
        )
        self.assertEqual(resp_confirm.status_code, 200)
        self.assertEqual(resp_confirm.data["status"], "confirmed")
        self.assertEqual(resp_confirm.data["bank_ref"], "CIPS-20261216-90421")
        self.assertEqual(resp_confirm.data["confirmed_by_name"], "Zhou Min")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "completed")
        self.assertTrue(Notification.objects.filter(user=self.buyer, ntype="payment_confirmed").exists())
