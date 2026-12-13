"""M4-M6 refinement tests: order scoping/CSV/incident alerts, logistics->order stage sync, doc audit-safe delete & notifications."""
from datetime import timedelta
from decimal import Decimal
import pytest
from django.urls import reverse
from django.utils import timezone

from accounts.models import Company, Role, User
from comms.models import Notification
from documents.models import Document, DocumentType
from logistics.models import Shipment
from orders.models import Order, OrderStage
from procurement.models import Offer, Request


@pytest.fixture
def m4_m6_env(db):
    r_buyer = Role.objects.create(code=Role.Code.BUYER, name_ru="Покупатель", name_cn="采购商")
    r_supplier = Role.objects.create(code=Role.Code.SUPPLIER, name_ru="Поставщик", name_cn="供应商")
    r_logistics = Role.objects.create(code=Role.Code.LOGISTICS, name_ru="Логистика", name_cn="物流")
    r_customs = Role.objects.create(code=Role.Code.CUSTOMS, name_ru="Таможня", name_cn="报关")

    co_b1 = Company.objects.create(name_ru="ООО Б1", name_cn="买方1", inn="7700077001", country="RU")
    co_b2 = Company.objects.create(name_ru="ООО Б2", name_cn="买方2", inn="7700077002", country="RU")
    co_s1 = Company.objects.create(name_ru="Завод С1", name_cn="工厂1", inn="9100077001", country="CN")

    b1 = User.objects.create_user(username="m4_b1", password="Password123!", full_name="Buyer 1", role=r_buyer, company=co_b1)
    b2 = User.objects.create_user(username="m4_b2", password="Password123!", full_name="Buyer 2", role=r_buyer, company=co_b2)
    s1 = User.objects.create_user(username="m4_s1", password="Password123!", full_name="Supplier 1", role=r_supplier, company=co_s1)
    log_u = User.objects.create_user(username="m4_log", password="Password123!", full_name="Logistics", role=r_logistics, company=co_b1)
    cust_u = User.objects.create_user(username="m4_cust", password="Password123!", full_name="Customs", role=r_customs, company=co_b1)

    today = timezone.localdate()
    rfq1 = Request.objects.create(number="TR-M4-1", buyer=b1, company=co_b1, title="Товар 1", category_code="CAT-1", qty=Decimal("10.000"))
    off1 = Offer.objects.create(request=rfq1, supplier=s1, supplier_company=co_s1, price=Decimal("15000.00"), currency="CNY", moq=Decimal("1.000"), lead_days=5, valid_until=today + timedelta(days=10))
    ord1 = Order.objects.create(number="ORD-M4-1", request=rfq1, offer=off1, buyer=b1, supplier=s1, buyer_company=co_b1, supplier_company=co_s1, total_amount=Decimal("15000.00"), currency="CNY")

    for idx, scode in enumerate(["RFQ_CONFIRMED", "PRODUCTION", "PACKAGING", "DISPATCHED", "CUSTOMS", "DELIVERED"]):
        OrderStage.objects.create(order=ord1, stage_code=scode, planned_date=today + timedelta(days=(idx + 1) * 2))

    rfq2 = Request.objects.create(number="TR-M4-2", buyer=b2, company=co_b2, title="Товар 2", category_code="CAT-1", qty=Decimal("5.000"))
    off2 = Offer.objects.create(request=rfq2, supplier=s1, supplier_company=co_s1, price=Decimal("9000.00"), currency="CNY", moq=Decimal("1.000"), lead_days=5, valid_until=today + timedelta(days=10))
    ord2 = Order.objects.create(number="ORD-M4-2", request=rfq2, offer=off2, buyer=b2, supplier=s1, buyer_company=co_b2, supplier_company=co_s1, total_amount=Decimal("9000.00"), currency="CNY")

    sh1 = Shipment.objects.create(order=ord1, number="PL-M5-1", carrier=co_b1, tracking_no="TRK-M5-1", created_by=log_u, status="prepared")
    dt = DocumentType.objects.create(code="INV-M6", name_ru="Инвойс", name_cn="商业发票")
    doc1 = Document.objects.create(order=ord1, doc_type=dt, file_hash="b" * 64, size_kb=50, uploaded_by=s1)

    return {"b1": b1, "b2": b2, "s1": s1, "log": log_u, "cust": cust_u, "ord1": ord1, "ord2": ord2, "sh1": sh1, "doc1": doc1}


@pytest.mark.django_db
def test_m4_orders_scoping_csv_and_incident_notification(client, m4_m6_env):
    b1, s1, log_u, ord1 = m4_m6_env["b1"], m4_m6_env["s1"], m4_m6_env["log"], m4_m6_env["ord1"]

    # Buyer 1 only sees Company 1 order
    client.force_login(b1)
    resp = client.get(reverse("orders:list"))
    assert resp.status_code == 200
    assert resp.context["total_orders"] == 1

    # Logistics CSV omits Amount column
    client.force_login(log_u)
    csv_resp = client.get(reverse("orders:list"), {"export": "csv"})
    assert csv_resp.status_code == 200
    csv_text = csv_resp.content.decode("utf-8-sig")
    assert "Amount" not in csv_text
    assert "ORD-M4-1" in csv_text

    # Logistics files incident -> notifies both buyer and supplier
    inc_resp = client.post(
        reverse("orders:incidents", args=[ord1.pk]),
        {"incident_type": "delay", "description": "Задержка на границе Маньчжурия"},
    )
    assert inc_resp.status_code == 302
    assert Notification.objects.filter(user=b1, order=ord1, ntype="incident").exists()
    assert Notification.objects.filter(user=s1, order=ord1, ntype="incident").exists()


@pytest.mark.django_db
def test_m5_tracking_event_syncs_order_stage_and_notifies_buyer(client, m4_m6_env):
    b1, log_u, ord1, sh1 = m4_m6_env["b1"], m4_m6_env["log"], m4_m6_env["ord1"], m4_m6_env["sh1"]

    client.force_login(log_u)
    resp = client.post(
        reverse("logistics:detail", args=[sh1.pk]),
        {"location": "Харбин склад", "status_code": "DISPATCHED"},
    )
    assert resp.status_code == 302

    ord1.refresh_from_db()
    assert ord1.status == Order.Status.SHIPPED
    dispatched_stage = OrderStage.objects.get(order=ord1, stage_code="DISPATCHED")
    assert dispatched_stage.status == OrderStage.Status.COMPLETED
    assert Notification.objects.filter(user=b1, order=ord1, ntype="shipment").exists()


@pytest.mark.django_db
def test_m6_document_verify_notify_and_audit_safe_delete(client, m4_m6_env):
    b1, s1, cust_u, ord1, doc1 = m4_m6_env["b1"], m4_m6_env["s1"], m4_m6_env["cust"], m4_m6_env["ord1"], m4_m6_env["doc1"]

    # Other user cannot delete s1's doc
    client.force_login(b1)
    assert client.post(reverse("documents:delete", args=[doc1.pk])).status_code == 403

    # Customs verifies doc -> notifies uploader s1
    client.force_login(cust_u)
    v_resp = client.post(reverse("orders:documents_upload", args=[ord1.pk]), {"verify_doc_id": doc1.pk})
    assert v_resp.status_code == 302
    doc1.refresh_from_db()
    assert doc1.status == "verified"
    assert Notification.objects.filter(user=s1, order=ord1, ntype="doc_verified").exists()

    # Uploader s1 CANNOT delete verified doc (audit protection)
    client.force_login(s1)
    del_resp = client.post(reverse("documents:delete", args=[doc1.pk]))
    assert del_resp.status_code == 302
    assert Document.objects.filter(pk=doc1.pk).exists()
