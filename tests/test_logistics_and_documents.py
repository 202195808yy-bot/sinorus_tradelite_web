"""End-to-end tests for Batch C (Cross-border Delivery): Logistics tracking & Documents checklist/upload."""
from datetime import timedelta
from decimal import Decimal
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from accounts.models import Company, Role, User
from documents.models import Document, DocumentType
from logistics.models import Shipment, TrackingEvent
from orders.models import Order
from procurement.models import Offer, Request


@pytest.fixture
def delivery_env(db):
    r_buyer = Role.objects.create(code=Role.Code.BUYER, name_ru="Покупатель", name_cn="采购商")
    r_supplier = Role.objects.create(code=Role.Code.SUPPLIER, name_ru="Поставщик", name_cn="供应商")
    r_logistics = Role.objects.create(code=Role.Code.LOGISTICS, name_ru="Логистика", name_cn="物流")
    r_customs = Role.objects.create(code=Role.Code.CUSTOMS, name_ru="Таможня", name_cn="报关")

    co_buyer = Company.objects.create(name_ru="ООО Покупатель", name_cn="买方", inn="7700022221", country="RU")
    co_sup = Company.objects.create(name_ru="Поставщик КНР", name_cn="卖方", inn="9100022221", country="CN")
    co_log = Company.objects.create(name_ru="ООО Логистика", name_cn="物流公司", inn="7700022222", country="RU")

    buyer = User.objects.create_user(username="db1", password="Password123!", full_name="Buyer", role=r_buyer, company=co_buyer)
    supplier = User.objects.create_user(username="ds1", password="Password123!", full_name="Supplier", role=r_supplier, company=co_sup)
    logistics = User.objects.create_user(username="dl1", password="Password123!", full_name="Logistics", role=r_logistics, company=co_log)
    customs = User.objects.create_user(username="dc1", password="Password123!", full_name="Customs", role=r_customs, company=co_log)

    today = timezone.localdate()
    rfq = Request.objects.create(number="TR-DEL-1", buyer=buyer, company=co_buyer, title="Груз", category_code="CAT-01", qty=Decimal("5.000"), status=Request.Status.CONFIRMED)
    offer = Offer.objects.create(request=rfq, supplier=supplier, supplier_company=co_sup, price=Decimal("60000.00"), currency="CNY", moq=Decimal("1.000"), lead_days=10, valid_until=today + timedelta(days=10), status=Offer.Status.ACCEPTED)
    order = Order.objects.create(number="ORD-DEL-1", request=rfq, offer=offer, buyer=buyer, supplier=supplier, buyer_company=co_buyer, supplier_company=co_sup, total_amount=Decimal("60000.00"), currency="CNY")

    dt_inv = DocumentType.objects.create(code="INVOICE", name_ru="Инвойс", name_cn="商业发票", is_required=True)
    dt_pack = DocumentType.objects.create(code="PACKING", name_ru="Упаковочный лист", name_cn="装箱单", is_required=True)

    return {
        "order": order,
        "buyer": buyer,
        "supplier": supplier,
        "logistics": logistics,
        "customs": customs,
        "dt_inv": dt_inv,
        "dt_pack": dt_pack,
    }


@pytest.mark.django_db
def test_shipment_create_tracking_and_rbac(client, delivery_env):
    order = delivery_env["order"]

    # Buyer cannot create shipment -> 403
    client.force_login(delivery_env["buyer"])
    assert client.get(reverse("logistics:create")).status_code == 403

    # Logistics creates shipment
    client.force_login(delivery_env["logistics"])
    create_resp = client.post(
        reverse("logistics:create"),
        {"order": order.pk, "vehicle_no": "B123CC 77", "tracking_no": "CN-RU-TEST-01"},
    )
    assert create_resp.status_code == 302
    sh = Shipment.objects.get(tracking_no="CN-RU-TEST-01")
    assert sh.status == "prepared"

    # Duplicate tracking_no rejected cleanly in form (200, no 500)
    dup = client.post(
        reverse("logistics:create"),
        {"order": order.pk, "vehicle_no": "B999CC 77", "tracking_no": "CN-RU-TEST-01"},
    )
    assert dup.status_code == 200
    assert "tracking_no" in dup.context["form"].errors

    detail_url = reverse("logistics:detail", args=[sh.pk])

    # Buyer cannot add tracking event -> 403
    client.force_login(delivery_env["buyer"])
    assert client.post(detail_url, {"location": "Harbin", "status_code": "DISPATCHED"}).status_code == 403

    # Logistics posts DISPATCHED -> sets departure_at
    client.force_login(delivery_env["logistics"])
    assert client.post(detail_url, {"location": "Харбин / 哈尔滨仓", "status_code": "DISPATCHED"}).status_code == 302
    sh.refresh_from_db()
    assert sh.status == "dispatched"
    assert sh.departure_at is not None

    # Customs posts BORDER_CLEARED
    client.force_login(delivery_env["customs"])
    assert client.post(detail_url, {"location": "МАПП Забайкальск", "status_code": "BORDER_CLEARED"}).status_code == 302
    sh.refresh_from_db()
    assert sh.status == "border_cleared"

    # Logistics posts DELIVERED -> sets arrival_at
    client.force_login(delivery_env["logistics"])
    assert client.post(detail_url, {"location": "Москва, склад", "status_code": "DELIVERED"}).status_code == 302
    sh.refresh_from_db()
    assert sh.status == "delivered"
    assert sh.arrival_at is not None
    assert TrackingEvent.objects.filter(shipment=sh).count() == 3

    # Search & filter on shipment list
    list_resp = client.get(reverse("logistics:list"), {"q": "CN-RU-TEST-01", "status": "delivered"})
    assert list_resp.status_code == 200
    assert b"CN-RU-TEST-01" in list_resp.content


@pytest.mark.django_db
def test_document_upload_sha256_dedup_and_customs_review(client, delivery_env, tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    order = delivery_env["order"]
    dt_inv = delivery_env["dt_inv"]
    upload_url = reverse("orders:documents_upload", args=[order.pk])
    checklist_url = reverse("orders:documents", args=[order.pk])

    # Supplier uploads invoice PDF
    client.force_login(delivery_env["supplier"])
    pdf_bytes = b"%PDF-1.4 demo trade invoice content"
    resp1 = client.post(
        upload_url,
        {
            "doc_type": dt_inv.pk,
            "file": SimpleUploadedFile("invoice.pdf", pdf_bytes, content_type="application/pdf"),
            "expires_at": (timezone.localdate() + timedelta(days=10)).isoformat(),
        },
    )
    assert resp1.status_code == 302
    assert Document.objects.filter(order=order, doc_type=dt_inv).count() == 1
    doc = Document.objects.get(order=order, doc_type=dt_inv)
    assert doc.status == "uploaded"

    # Re-uploading identical file is caught by SHA-256 dedup (no 500 IntegrityError)
    resp_dup = client.post(
        upload_url,
        {
            "doc_type": dt_inv.pk,
            "file": SimpleUploadedFile("invoice_copy.pdf", pdf_bytes, content_type="application/pdf"),
        },
    )
    assert resp_dup.status_code == 302
    assert Document.objects.filter(order=order, doc_type=dt_inv).count() == 1

    # Checklist shows 50% completeness (1 of 2 required docs) & expiring soon alert
    chk = client.get(checklist_url)
    assert chk.status_code == 200
    assert chk.context["completeness_pct"] == 50

    # Supplier cannot verify document -> 403
    assert client.post(upload_url, {"verify_doc_id": doc.pk}).status_code == 403

    # Customs verifies document
    client.force_login(delivery_env["customs"])
    assert client.post(upload_url, {"verify_doc_id": doc.pk}).status_code == 302
    doc.refresh_from_db()
    assert doc.status == "verified"
    assert doc.verified_by == delivery_env["customs"]

    # Customs can also reject an uploaded document if discrepancy found
    client.force_login(delivery_env["supplier"])
    pl_file = SimpleUploadedFile("packing_list.pdf", b"%PDF-1.4 packing list", content_type="application/pdf")
    assert client.post(upload_url, {"doc_type": delivery_env["dt_pack"].pk, "file": pl_file}).status_code == 302
    doc_pl = Document.objects.get(order=order, doc_type=delivery_env["dt_pack"])

    client.force_login(delivery_env["customs"])
    assert client.post(upload_url, {"reject_doc_id": doc_pl.pk}).status_code == 302
    doc_pl.refresh_from_db()
    assert doc_pl.status == "rejected"
