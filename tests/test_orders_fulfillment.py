"""End-to-end tests for Batch B (Fulfillment Core): Orders, 6-stage progression, and Incidents."""
from datetime import timedelta
from decimal import Decimal
import pytest
from django.urls import reverse
from django.utils import timezone

from accounts.models import Company, Role, User
from logistics.models import Shipment
from orders.models import Incident, Order, OrderStage
from procurement.models import Offer, Request


@pytest.fixture
def order_env(db):
    r_buyer = Role.objects.create(code=Role.Code.BUYER, name_ru="Покупатель", name_cn="采购商")
    r_supplier = Role.objects.create(code=Role.Code.SUPPLIER, name_ru="Поставщик", name_cn="供应商")
    r_logistics = Role.objects.create(code=Role.Code.LOGISTICS, name_ru="Логистика", name_cn="物流")
    r_customs = Role.objects.create(code=Role.Code.CUSTOMS, name_ru="Таможня", name_cn="报关")
    r_finance = Role.objects.create(code=Role.Code.FINANCE, name_ru="Финансы", name_cn="财务")

    co_buyer = Company.objects.create(name_ru="ООО Покупатель", name_cn="买方", inn="7700011111", country="RU")
    co_sup = Company.objects.create(name_ru="Поставщик КНР", name_cn="卖方", inn="9100011111", country="CN")

    buyer = User.objects.create_user(username="ob", password="Password123!", full_name="Buyer", role=r_buyer, company=co_buyer)
    supplier = User.objects.create_user(username="os", password="Password123!", full_name="Supplier", role=r_supplier, company=co_sup)
    logistics = User.objects.create_user(username="ol", password="Password123!", full_name="Logistics", role=r_logistics, company=co_buyer)
    customs = User.objects.create_user(username="oc", password="Password123!", full_name="Customs", role=r_customs, company=co_buyer)
    finance = User.objects.create_user(username="of", password="Password123!", full_name="Finance", role=r_finance, company=co_buyer)

    today = timezone.localdate()
    rfq = Request.objects.create(
        number="TR-ORD-1",
        buyer=buyer,
        company=co_buyer,
        title="Оборудование",
        category_code="CAT-01",
        qty=Decimal("10.000"),
        status=Request.Status.CONFIRMED,
    )
    offer = Offer.objects.create(
        request=rfq,
        supplier=supplier,
        supplier_company=co_sup,
        price=Decimal("120000.00"),
        currency="CNY",
        moq=Decimal("5.000"),
        lead_days=10,
        valid_until=today + timedelta(days=15),
        status=Offer.Status.ACCEPTED,
    )
    order = Order.objects.create(
        number="ORD-2026-9001",
        request=rfq,
        offer=offer,
        buyer=buyer,
        supplier=supplier,
        buyer_company=co_buyer,
        supplier_company=co_sup,
        total_amount=Decimal("120000.00"),
        currency="CNY",
        status=Order.Status.CREATED,
    )
    stages = {}
    for idx, code in enumerate(["RFQ_CONFIRMED", "PRODUCTION", "PACKAGING", "DISPATCHED", "CUSTOMS", "DELIVERED", "SETTLED"]):
        stages[code] = OrderStage.objects.create(
            order=order,
            stage_code=code,
            planned_date=today + timedelta(days=(idx + 1) * 2),
        )
    return {
        "order": order,
        "stages": stages,
        "buyer": buyer,
        "supplier": supplier,
        "logistics": logistics,
        "customs": customs,
        "finance": finance,
    }


@pytest.mark.django_db
def test_order_stage_progression_syncs_status_and_rbac(client, order_env):
    order = order_env["order"]
    stages = order_env["stages"]
    detail_url = reverse("orders:detail", args=[order.pk])

    # Buyer cannot advance fulfillment stage -> 403
    client.force_login(order_env["buyer"])
    assert client.post(detail_url, {"action": "update_stage", "stage_id": stages["PRODUCTION"].pk}).status_code == 403

    # Supplier completes RFQ_CONFIRMED then PRODUCTION -> order status becomes IN_PROGRESS
    client.force_login(order_env["supplier"])
    assert client.post(detail_url, {"action": "update_stage", "stage_id": stages["RFQ_CONFIRMED"].pk, "stage_status": "completed"}).status_code == 302
    resp = client.post(detail_url, {"action": "update_stage", "stage_id": stages["PRODUCTION"].pk, "stage_status": "completed"})
    assert resp.status_code == 302
    order.refresh_from_db()
    stages["PRODUCTION"].refresh_from_db()
    assert order.status == Order.Status.IN_PROGRESS
    assert stages["PRODUCTION"].actual_date is not None
    assert stages["PRODUCTION"].version == 2

    # Supplier completes PACKAGING and registers shipment before DISPATCHED
    assert client.post(detail_url, {"action": "update_stage", "stage_id": stages["PACKAGING"].pk, "stage_status": "completed"}).status_code == 302
    Shipment.objects.create(order=order, number="PL-ORD-9001", carrier=order.supplier_company, created_by=order_env["logistics"])

    # Logistics marks DISPATCHED completed -> order status becomes SHIPPED
    client.force_login(order_env["logistics"])
    assert client.post(detail_url, {"action": "update_stage", "stage_id": stages["DISPATCHED"].pk, "stage_status": "completed"}).status_code == 302
    order.refresh_from_db()
    assert order.status == Order.Status.SHIPPED

    # Customs marks CUSTOMS completed -> order status becomes CUSTOMS
    client.force_login(order_env["customs"])
    assert client.post(detail_url, {"action": "update_stage", "stage_id": stages["CUSTOMS"].pk, "stage_status": "completed"}).status_code == 302
    order.refresh_from_db()
    assert order.status == Order.Status.CUSTOMS

    # Logistics marks DELIVERED completed -> order status becomes DELIVERED
    client.force_login(order_env["logistics"])
    assert client.post(detail_url, {"action": "update_stage", "stage_id": stages["DELIVERED"].pk, "stage_status": "completed"}).status_code == 302
    order.refresh_from_db()
    assert order.status == Order.Status.DELIVERED

    # Supplier cannot confirm final order completion -> 403
    client.force_login(order_env["supplier"])
    assert client.post(detail_url, {"action": "complete_order"}).status_code == 403

    # Buyer confirms order completion -> COMPLETED
    client.force_login(order_env["buyer"])
    assert client.post(detail_url, {"action": "complete_order"}).status_code == 302
    order.refresh_from_db()
    assert order.status == Order.Status.COMPLETED

    # Order list filter & search works
    list_resp = client.get(reverse("orders:list"), {"status": Order.Status.COMPLETED, "q": "9001"})
    assert list_resp.status_code == 200
    assert b"ORD-2026-9001" in list_resp.content


@pytest.mark.django_db
def test_order_incident_lifecycle_and_rbac(client, order_env):
    order = order_env["order"]
    inc_url = reverse("orders:incidents", args=[order.pk])

    # Finance cannot access incidents page -> 403
    client.force_login(order_env["finance"])
    assert client.get(inc_url).status_code == 403

    # Logistics registers an incident
    client.force_login(order_env["logistics"])
    create_resp = client.post(
        inc_url,
        {
            "action": "create",
            "incident_type": "delay",
            "description": "Очередь на МАПП Забайкальск 12 часов.",
            "photo_url": "",
        },
    )
    assert create_resp.status_code == 302
    inc = Incident.objects.get(order=order, incident_type="delay")
    assert inc.status == "open"
    assert inc.resolved_at is None

    # Resolve incident
    resolve_resp = client.post(inc_url, {"action": "resolve", "incident_id": inc.pk})
    assert resolve_resp.status_code == 302
    inc.refresh_from_db()
    assert inc.status == "resolved"
    assert inc.resolved_at is not None
