"""M0 (Общие экраны и навигация) test suite: Dashboard, Global Search, Language Switch, Health Check."""
from datetime import timedelta
from decimal import Decimal
import pytest
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Company, Role, User
from documents.models import Document, DocumentType
from finance.models import Payment
from logistics.models import Shipment
from orders.models import Order
from procurement.models import Offer, Request


@pytest.fixture
def m0_env(db):
    r_buyer = Role.objects.create(code=Role.Code.BUYER, name_ru="Покупатель", name_cn="采购商")
    r_logistics = Role.objects.create(code=Role.Code.LOGISTICS, name_ru="Логистика", name_cn="物流")

    co_a = Company.objects.create(name_ru="ООО Восток", name_cn="东方贸易", inn="7700011111", country="RU")
    co_b = Company.objects.create(name_ru="ООО Запад", name_cn="西方贸易", inn="7700022222", country="RU")
    co_cn = Company.objects.create(name_ru="Харбин Завод", name_cn="哈尔滨工厂", inn="9100011111", country="CN")

    buyer_a = User.objects.create_user(username="m0_buyer_a", password="Password123!", full_name="Buyer A", role=r_buyer, company=co_a)
    buyer_b = User.objects.create_user(username="m0_buyer_b", password="Password123!", full_name="Buyer B", role=r_buyer, company=co_b)
    log_u = User.objects.create_user(username="m0_log", password="Password123!", full_name="Logistics", role=r_logistics, company=co_a)

    today = timezone.localdate()
    rfq_a = Request.objects.create(number="TR-M0-A", buyer=buyer_a, company=co_a, title="Подшипники A", category_code="CAT-01", qty=Decimal("10.000"))
    off_a = Offer.objects.create(request=rfq_a, supplier=log_u, supplier_company=co_cn, price=Decimal("10000.00"), currency="CNY", moq=Decimal("1.000"), lead_days=5, valid_until=today + timedelta(days=7))
    ord_a = Order.objects.create(number="ORD-M0-A", request=rfq_a, offer=off_a, buyer=buyer_a, supplier=log_u, buyer_company=co_a, supplier_company=co_cn, total_amount=Decimal("10000.00"), currency="CNY")

    rfq_b = Request.objects.create(number="TR-M0-B", buyer=buyer_b, company=co_b, title="Подшипники B", category_code="CAT-01", qty=Decimal("20.000"))
    off_b = Offer.objects.create(request=rfq_b, supplier=log_u, supplier_company=co_cn, price=Decimal("25000.00"), currency="CNY", moq=Decimal("1.000"), lead_days=5, valid_until=today + timedelta(days=7))
    ord_b = Order.objects.create(number="ORD-M0-B", request=rfq_b, offer=off_b, buyer=buyer_b, supplier=log_u, buyer_company=co_b, supplier_company=co_cn, total_amount=Decimal("25000.00"), currency="CNY")

    Shipment.objects.create(order=ord_a, number="PL-M0-A", carrier=co_a, tracking_no="TRK-M0-A", created_by=log_u, status="in_transit")
    Payment.objects.create(order=ord_a, number="INV-M0-A", amount=Decimal("10000.00"), currency="CNY", status=Payment.Status.PENDING)
    Payment.objects.create(order=ord_b, number="INV-M0-B", amount=Decimal("25000.00"), currency="CNY", status=Payment.Status.PENDING)

    dt = DocumentType.objects.create(code="CERT-EAC", name_ru="Сертификат ЕАС", name_cn="海关联盟证书")
    Document.objects.create(
        order=ord_a,
        doc_type=dt,
        file_hash="a" * 64,
        size_kb=120,
        expires_at=today + timedelta(days=10),
        uploaded_by=buyer_a,
    )

    return {"buyer_a": buyer_a, "buyer_b": buyer_b, "logistics": log_u}


@pytest.mark.django_db
def test_m0_dashboard_company_scoping_and_role_hiding(client, m0_env):
    # Buyer A only sees Company A orders, shipments, expiring docs, and payments
    client.force_login(m0_env["buyer_a"])
    resp = client.get(reverse("core:dashboard"))
    assert resp.status_code == 200
    assert resp.context["can_commercial"] is True
    assert resp.context["active_orders"] == 1
    assert resp.context["pending_payments"] == Decimal("10000.00")
    assert resp.context["expiring_docs"] == 1
    assert len(resp.context["active_shipment_list"]) == 1
    assert len(resp.context["expiring_doc_list"]) == 1

    # Logistics does NOT see financial pending_payments KPI
    client.force_login(m0_env["logistics"])
    resp_log = client.get(reverse("core:dashboard"))
    assert resp_log.status_code == 200
    assert resp_log.context["can_commercial"] is False
    assert resp_log.context["pending_payments"] is None
    assert resp_log.context["active_orders"] == 2


@pytest.mark.django_db
def test_m0_global_search_documents_and_scope_filter(client, m0_env):
    client.force_login(m0_env["buyer_a"])

    # Document search hits CERT-EAC and ignores Company B order
    resp = client.get(reverse("core:search"), {"q": "CERT-EAC", "scope": "documents"})
    assert resp.status_code == 200
    assert resp.context["scope"] == "documents"
    assert resp.context["documents"].count() == 1
    assert resp.context["orders"].count() == 0

    # Company scoping prevents Buyer A from seeing Company B's order ORD-M0-B
    resp_b = client.get(reverse("core:search"), {"q": "ORD-M0-B"})
    assert resp_b.status_code == 200
    assert resp_b.context["orders"].count() == 0


@pytest.mark.django_db
def test_m0_language_switch_and_safe_redirect(client, m0_env):
    user = m0_env["buyer_a"]
    client.force_login(user)

    resp = client.post(reverse("core:switch_language"), {"lang": "zh-hans", "next": "/search/?q=ORD"})
    assert resp.status_code == 302
    assert resp["Location"] == "/search/?q=ORD"
    assert resp.cookies[settings.LANGUAGE_COOKIE_NAME].value == "zh-hans"
    user.refresh_from_db()
    assert user.locale == User.Locale.ZH

    # Open redirect attempt falls back to "/"
    resp_evil = client.post(reverse("core:switch_language"), {"lang": "ru", "next": "https://evil.example/phish"})
    assert resp_evil.status_code == 302
    assert resp_evil["Location"] == "/"


@pytest.mark.django_db
def test_m0_health_check_endpoint(client):
    resp = client.get(reverse("core:health"))
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["database"] == "ok"
