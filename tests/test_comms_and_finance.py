"""End-to-end tests for Batch D (Collaboration & Settlement): Comms (chat/tasks) & Finance (payments/reconciliation/charts)."""
from datetime import timedelta
from decimal import Decimal
import pytest
from django.urls import reverse
from django.utils import timezone

from accounts.models import Company, Role, User
from comms.models import Message, Notification
from finance.models import Payment
from orders.models import Order
from procurement.models import Offer, Request


@pytest.fixture
def collab_env(db):
    r_buyer = Role.objects.create(code=Role.Code.BUYER, name_ru="Покупатель", name_cn="采购商")
    r_supplier = Role.objects.create(code=Role.Code.SUPPLIER, name_ru="Поставщик", name_cn="供应商")
    r_finance = Role.objects.create(code=Role.Code.FINANCE, name_ru="Финансы", name_cn="财务")

    co_buyer = Company.objects.create(name_ru="ООО Покупатель", name_cn="买方", inn="7700033331", country="RU")
    co_sup = Company.objects.create(name_ru="Поставщик КНР", name_cn="卖方", inn="9100033331", country="CN")

    buyer = User.objects.create_user(username="cb1", password="Password123!", full_name="Buyer", role=r_buyer, company=co_buyer)
    supplier = User.objects.create_user(username="cs1", password="Password123!", full_name="Supplier", role=r_supplier, company=co_sup)
    finance = User.objects.create_user(username="cf1", password="Password123!", full_name="Finance", role=r_finance, company=co_buyer)

    today = timezone.localdate()
    rfq = Request.objects.create(number="TR-FIN-1", buyer=buyer, company=co_buyer, title="Товар", category_code="CAT-01", qty=Decimal("20.000"), status=Request.Status.CONFIRMED)
    offer = Offer.objects.create(request=rfq, supplier=supplier, supplier_company=co_sup, price=Decimal("100000.00"), currency="CNY", moq=Decimal("10.000"), lead_days=10, valid_until=today + timedelta(days=10), status=Offer.Status.ACCEPTED)
    order = Order.objects.create(number="ORD-FIN-1", request=rfq, offer=offer, buyer=buyer, supplier=supplier, buyer_company=co_buyer, supplier_company=co_sup, total_amount=Decimal("100000.00"), currency="CNY")

    return {"order": order, "buyer": buyer, "supplier": supplier, "finance": finance}


@pytest.mark.django_db
def test_bilingual_chat_and_task_notifications(client, collab_env):
    order = collab_env["order"]
    buyer = collab_env["buyer"]
    supplier = collab_env["supplier"]

    chat_url = reverse("orders:chat", args=[order.pk])
    tasks_url = reverse("comms:tasks")

    # Buyer sends a bilingual message
    client.force_login(buyer)
    assert client.get(chat_url).status_code == 200
    resp = client.post(chat_url, {"body_original": "Просим ускорить отгрузку", "src_lang": "ru-RU", "dst_lang": "zh-CN"})
    assert resp.status_code == 302

    msg = Message.objects.get(sender=buyer)
    assert "[Auto ru-RU→zh-CN]" in msg.body_translated

    # Supplier automatically received unread notification
    notif = Notification.objects.get(user=supplier, ntype="new_message")
    assert not notif.is_read

    client.force_login(supplier)
    tasks_resp = client.get(tasks_url, {"filter": "unread"})
    assert tasks_resp.status_code == 200
    assert tasks_resp.context["unread_count"] == 1

    # Mark single notification read
    assert client.post(tasks_url, {"mark_read_id": notif.pk}).status_code == 302
    notif.refresh_from_db()
    assert notif.is_read

    # Create 2 more unread notifications and test mark_all_read
    Notification.objects.create(user=supplier, order=order, ntype="new_message", title="T1", body="B1")
    Notification.objects.create(user=supplier, order=order, ntype="new_message", title="T2", body="B2")
    assert client.post(tasks_url, {"action": "mark_all_read"}).status_code == 302
    assert Notification.objects.filter(user=supplier, is_read=False).count() == 0


@pytest.mark.django_db
def test_payments_reconciliation_and_analytics_charts(client, collab_env):
    order = collab_env["order"]
    supplier = collab_env["supplier"]
    finance = collab_env["finance"]

    pay_url = reverse("finance:payments")
    recon_url = reverse("finance:reconciliation", args=[order.pk])
    analytics_url = reverse("finance:analytics")

    # Finance validation check (negative amount rejected cleanly)
    client.force_login(finance)
    bad = client.post(pay_url, {"order": order.pk, "number": "INV-BAD", "amount": "-50", "currency": "CNY", "method": "bank_transfer"})
    assert bad.status_code == 200
    assert "amount" in bad.context["form"].errors

    # Finance creates first tranche invoice (40,000 CNY)
    r1 = client.post(pay_url, {"order": order.pk, "number": "INV-2026-01", "amount": "40000.00", "currency": "CNY", "method": "cips", "bank_ref": "CIPS-9988"})
    assert r1.status_code == 302
    p1 = Payment.objects.get(number="INV-2026-01")

    # Duplicate invoice number rejected cleanly
    dup = client.post(pay_url, {"order": order.pk, "number": "INV-2026-01", "amount": "10000.00", "currency": "CNY", "method": "cips"})
    assert dup.status_code == 200
    assert "number" in dup.context["form"].errors

    # Supplier cannot confirm payment -> 403
    client.force_login(supplier)
    assert client.post(pay_url, {"confirm_id": p1.pk}).status_code == 403

    # Finance confirms payment -> notifies supplier
    client.force_login(finance)
    assert client.post(pay_url, {"confirm_id": p1.pk}).status_code == 302
    p1.refresh_from_db()
    assert p1.status == Payment.Status.CONFIRMED
    assert p1.confirmed_by == finance
    assert Notification.objects.filter(user=supplier, ntype="payment_confirmed").exists()

    # Reconciliation calculates exact paid_total & balance (100,000 - 40,000 = 60,000)
    recon_resp = client.get(recon_url)
    assert recon_resp.status_code == 200
    assert recon_resp.context["paid_total"] == Decimal("40000.00")
    assert recon_resp.context["balance"] == Decimal("60000.00")
    assert recon_resp.context["paid_pct"] == 40

    # Analytics renders chart_data JSON and exports CSV
    ana_resp = client.get(analytics_url)
    assert ana_resp.status_code == 200
    assert b"tl-analytics-chart-data" in ana_resp.content
    assert ana_resp.context["confirmed_paid"] == Decimal("40000.00")

    csv_resp = client.get(analytics_url, {"export": "csv"})
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp["Content-Type"]
    assert b"ORD-FIN-1" in csv_resp.content
