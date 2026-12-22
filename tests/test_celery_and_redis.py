"""Automated tests for N5 (Celery Task Queue) and N7 (Redis 7 Cache & Broker)."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.test import TestCase

from accounts.models import Company, Role, User
from comms.models import Message, MessageThread, Notification, ThreadParticipant
from comms.tasks import dispatch_push_notification_async, translate_message_async
from documents.models import Document
from documents.tasks import build_order_summary_pdf_bytes, generate_order_pdf_document_async
from finance.fx import FX_CACHE_KEY, get_live_fx_rates
from finance.tasks import refresh_fx_rates_cache_async
from orders.models import Order
from procurement.models import Offer, Request
from sinorus_tradelite.settings import build_cache_config


class CeleryAndRedisInfrastructureTests(TestCase):
    def test_docker_compose_defines_n7_redis_and_n5_celery_worker(self):
        compose_path = Path(settings.BASE_DIR) / "docker-compose.yml"
        content = compose_path.read_text(encoding="utf-8")

        self.assertIn("image: redis:7-alpine", content)
        self.assertIn("6379:6379", content)
        self.assertIn("celery_worker:", content)
        self.assertIn("celery -A sinorus_tradelite worker", content)
        self.assertIn("--queues=default,translation,documents,notifications", content)
        self.assertIn("REDIS_URL: \"redis://redis:6379/0\"", content)
        self.assertIn("CELERY_BROKER_URL: \"redis://redis:6379/1\"", content)
        self.assertIn("CELERY_RESULT_BACKEND: \"redis://redis:6379/2\"", content)

    def test_build_cache_config_switches_to_redis_when_configured(self):
        redis_cfg = build_cache_config(redis_url="redis://redis:6379/0", has_redis_pkg=True)
        self.assertEqual(redis_cfg["default"]["BACKEND"], "django.core.cache.backends.redis.RedisCache")
        self.assertEqual(redis_cfg["default"]["LOCATION"], "redis://redis:6379/0")
        self.assertEqual(redis_cfg["default"]["TIMEOUT"], 3600)

        local_cfg = build_cache_config(redis_url="", has_redis_pkg=False)
        self.assertEqual(local_cfg["default"]["BACKEND"], "django.core.cache.backends.locmem.LocMemCache")

    def test_celery_settings_routes_and_reliability_flags(self):
        self.assertTrue(settings.CELERY_TASK_ACKS_LATE)
        self.assertEqual(settings.CELERY_WORKER_PREFETCH_MULTIPLIER, 1)
        self.assertEqual(settings.CELERY_TASK_SERIALIZER, "json")
        self.assertIn("comms.tasks.translate_message_async", settings.CELERY_TASK_ROUTES)
        self.assertIn("comms.tasks.dispatch_push_notification_async", settings.CELERY_TASK_ROUTES)
        self.assertIn("documents.tasks.generate_order_pdf_document_async", settings.CELERY_TASK_ROUTES)


class RedisFxCacheTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_fx_rates_cached_for_one_hour_and_refreshable_via_celery_task(self):
        sample_rates = {
            "base": "CNY",
            "cny_to_rub": 12.85,
            "usd_to_cny": 7.18,
            "usd_to_rub": 92.263,
            "source": "CBR",
            "is_live": True,
            "updated_at": "2026-12-22T00:00:00+00:00",
        }
        with patch("finance.fx._fetch_from_cbr", return_value=sample_rates) as mock_cbr:
            first = get_live_fx_rates()
            second = get_live_fx_rates()

        self.assertEqual(first["cny_to_rub"], 12.85)
        self.assertEqual(second["cny_to_rub"], 12.85)
        self.assertEqual(mock_cbr.call_count, 1)
        self.assertIsNotNone(cache.get(FX_CACHE_KEY))

        updated_rates = dict(sample_rates, cny_to_rub=13.05)
        with patch("finance.fx._fetch_from_cbr", return_value=updated_rates):
            refreshed = refresh_fx_rates_cache_async.delay().get()
        self.assertEqual(refreshed["cny_to_rub"], 13.05)
        self.assertEqual(cache.get(FX_CACHE_KEY)["cny_to_rub"], 13.05)


class CeleryDomainTasksTests(TestCase):
    def setUp(self):
        from datetime import date, timedelta

        cache.clear()
        self.buyer_role, _ = Role.objects.get_or_create(
            code="buyer",
            defaults={"name_ru": "Покупатель", "name_cn": "采购商"},
        )
        self.supplier_role, _ = Role.objects.get_or_create(
            code="supplier",
            defaults={"name_ru": "Поставщик", "name_cn": "供应商"},
        )
        self.buyer_co = Company.objects.create(
            name_ru="ООО СеверИмпорт",
            name_cn="北方进口公司",
            country="RU",
            inn="7701000001",
        )
        self.supplier_co = Company.objects.create(
            name_ru="Shenzhen HuaTai Co.",
            name_cn="深圳华泰实业",
            country="CN",
            inn="914403000001",
        )
        self.buyer = User.objects.create_user(
            username="buyer_n5",
            password="Password123!",
            role=self.buyer_role,
            company=self.buyer_co,
            full_name="Ivan Petrov",
        )
        self.supplier = User.objects.create_user(
            username="supplier_n5",
            password="Password123!",
            role=self.supplier_role,
            company=self.supplier_co,
            full_name="Li Wei",
        )
        self.req = Request.objects.create(
            number="RFQ-2026-N501",
            buyer=self.buyer,
            company=self.buyer_co,
            title="CNC Servo Motors",
            category_code="MACHINERY",
            qty=Decimal("10.000"),
            status="confirmed",
        )
        self.offer = Offer.objects.create(
            request=self.req,
            supplier=self.supplier,
            supplier_company=self.supplier_co,
            price=Decimal("4500.00"),
            currency="CNY",
            moq=Decimal("5.000"),
            lead_days=14,
            valid_until=date.today() + timedelta(days=30),
            status="accepted",
        )
        self.order = Order.objects.create(
            number="TR-2026-N501",
            request=self.req,
            offer=self.offer,
            buyer=self.buyer,
            supplier=self.supplier,
            buyer_company=self.buyer_co,
            supplier_company=self.supplier_co,
            total_amount=Decimal("45000.00"),
            currency="CNY",
        )
        self.thread = MessageThread.objects.create(order=self.order, subject="Order TR-2026-N501")
        ThreadParticipant.objects.create(thread=self.thread, user=self.buyer)
        ThreadParticipant.objects.create(thread=self.thread, user=self.supplier)

    def test_translate_message_async_persists_and_is_idempotent(self):
        msg = Message.objects.create(
            thread=self.thread,
            sender=self.buyer,
            body_original="Просим подтвердить дату отгрузки",
            body_translated="",
            src_lang="ru-RU",
            dst_lang="zh-CN",
        )
        with patch("comms.translator.translate_trade_message", return_value="请确认发货日期") as mock_tr:
            res1 = translate_message_async.delay(msg.id).get()
            res2 = translate_message_async.delay(msg.id).get()

        msg.refresh_from_db()
        self.assertEqual(res1["status"], "translated")
        self.assertEqual(res2["status"], "skipped_already_translated")
        self.assertEqual(msg.body_translated, "请确认发货日期")
        self.assertEqual(mock_tr.call_count, 1)

    def test_dispatch_push_notification_async_sets_sent_at_and_is_idempotent(self):
        notif = Notification.objects.create(
            user=self.supplier,
            order=self.order,
            ntype="new_message",
            title="New message",
            body="Please confirm shipment date",
        )
        self.assertIsNone(notif.sent_at)

        res1 = dispatch_push_notification_async.delay(notif.id).get()
        res2 = dispatch_push_notification_async.delay(notif.id).get()

        notif.refresh_from_db()
        self.assertEqual(res1["status"], "sent")
        self.assertEqual(res2["status"], "skipped_already_sent")
        self.assertIsNotNone(notif.sent_at)

    def test_generate_order_pdf_document_async_creates_valid_pdf_idempotently(self):
        raw_pdf = build_order_summary_pdf_bytes(self.order, doc_type_code="INV")
        self.assertTrue(raw_pdf.startswith(b"%PDF-1.4\n"))
        self.assertIn(b"TR-2026-N501", raw_pdf)
        self.assertTrue(raw_pdf.endswith(b"%%EOF\n"))

        res1 = generate_order_pdf_document_async.delay(self.order.id, "INV", self.supplier.id).get()
        res2 = generate_order_pdf_document_async.delay(self.order.id, "INV", self.supplier.id).get()

        self.assertEqual(res1["status"], "generated")
        self.assertEqual(res2["status"], "exists_idempotent")
        self.assertEqual(res1["document_id"], res2["document_id"])
        self.assertEqual(Document.objects.filter(order=self.order).count(), 1)
