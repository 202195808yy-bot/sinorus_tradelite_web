"""M8-M11 refinement tests: notification filters/cleanup, finance scoping/CSV/invoice PDF, company verify, audit CSV & dual-client sync API."""
from datetime import timedelta
from decimal import Decimal
import json
import uuid
import pytest
from django.urls import reverse
from django.utils import timezone

from accounts.models import Company, Role, User
from admin_panel.models import AuditLog, SyncLog
from comms.models import Notification
from finance.models import Payment
from orders.models import Order
from procurement.models import Offer, Request


@pytest.fixture
def m8_m11_env(db):
    r_admin = Role.objects.create(code=Role.Code.ADMIN, name_ru="Админ", name_cn="管理员")
    r_buyer = Role.objects.create(code=Role.Code.BUYER, name_ru="Покупатель", name_cn="采购商")

    co_a = Company.objects.create(name_ru="ООО М8-А", name_cn="M8公司A", inn="7700099001", country="RU")
    co_b = Company.objects.create(name_ru="ООО М8-Б", name_cn="M8公司B", inn="7700099002", country="RU")
    co_cn = Company.objects.create(name_ru="Завод М9", name_cn="M9工厂", inn="9100099001", country="CN")

    adm = User.objects.create_user(username="m11_adm", password="Password123!", full_name="Admin M11", role=r_admin, company=co_a)
    b_a = User.objects.create_user(username="m8_ba", password="Password123!", full_name="Buyer A", role=r_buyer, company=co_a)
    b_b = User.objects.create_user(username="m8_bb", password="Password123!", full_name="Buyer B", role=r_buyer, company=co_b)

    today = timezone.localdate()
    rfq_a = Request.objects.create(number="TR-M10-A", buyer=b_a, company=co_a, title="Товар А", category_code="CAT-1", qty=Decimal("5.000"))
    off_a = Offer.objects.create(request=rfq_a, supplier=adm, supplier_company=co_cn, price=Decimal("30000.00"), currency="CNY", moq=Decimal("1.000"), lead_days=5, valid_until=today + timedelta(days=5))
    ord_a = Order.objects.create(number="ORD-M10-A", request=rfq_a, offer=off_a, buyer=b_a, supplier=adm, buyer_company=co_a, supplier_company=co_cn, total_amount=Decimal("30000.00"), currency="CNY")

    rfq_b = Request.objects.create(number="TR-M10-B", buyer=b_b, company=co_b, title="Товар Б", category_code="CAT-1", qty=Decimal("5.000"))
    off_b = Offer.objects.create(request=rfq_b, supplier=adm, supplier_company=co_cn, price=Decimal("60000.00"), currency="CNY", moq=Decimal("1.000"), lead_days=5, valid_until=today + timedelta(days=5))
    ord_b = Order.objects.create(number="ORD-M10-B", request=rfq_b, offer=off_b, buyer=b_b, supplier=adm, buyer_company=co_b, supplier_company=co_cn, total_amount=Decimal("60000.00"), currency="CNY")

    pay_a = Payment.objects.create(order=ord_a, number="INV-M10-A", amount=Decimal("30000.00"), currency="CNY", status=Payment.Status.PENDING)
    Payment.objects.create(order=ord_b, number="INV-M10-B", amount=Decimal("60000.00"), currency="CNY", status=Payment.Status.PENDING)

    Notification.objects.create(user=b_a, order=ord_a, ntype="shipment", title="Ship", body="Body 1", is_read=False)
    Notification.objects.create(user=b_a, order=ord_a, ntype="incident", title="Inc", body="Body 2", is_read=True)

    return {"adm": adm, "b_a": b_a, "b_b": b_b, "pay_a": pay_a, "co_b": co_b}


@pytest.mark.django_db
def test_m8_tasks_type_filter_and_clear_read(client, m8_m11_env):
    b_a = m8_m11_env["b_a"]
    client.force_login(b_a)

    resp = client.get(reverse("comms:tasks"), {"ntype": "shipment"})
    assert resp.status_code == 200
    assert len(resp.context["notifications"]) == 1

    clr = client.post(reverse("comms:tasks"), {"action": "clear_read"})
    assert clr.status_code == 302
    assert Notification.objects.filter(user=b_a, is_read=True).count() == 0
    assert Notification.objects.filter(user=b_a, is_read=False).count() == 1


@pytest.mark.django_db
def test_m9_m10_finance_scoping_csv_and_invoice_print(client, m8_m11_env):
    b_a, pay_a = m8_m11_env["b_a"], m8_m11_env["pay_a"]
    client.force_login(b_a)

    # Buyer A only sees Company A payment
    plist = client.get(reverse("finance:payments"))
    assert plist.status_code == 200
    assert plist.context["total_payments"] == 1

    # CSV export works
    csv_resp = client.get(reverse("finance:payments"), {"export": "csv"})
    assert csv_resp.status_code == 200
    text = csv_resp.content.decode("utf-8-sig")
    assert "INV-M10-A" in text
    assert "INV-M10-B" not in text

    # FR-033 printable invoice view renders cleanly
    inv_resp = client.get(reverse("finance:invoice_print", args=[pay_a.pk]))
    assert inv_resp.status_code == 200
    assert "INV-M10-A".encode() in inv_resp.content


@pytest.mark.django_db
def test_m11_company_verify_audit_csv_and_dual_client_sync(client, m8_m11_env):
    adm, b_b, co_b = m8_m11_env["adm"], m8_m11_env["b_b"], m8_m11_env["co_b"]
    client.force_login(adm)

    # Admin verifies Company B -> sets verified_at and writes AuditLog
    v_resp = client.post(reverse("admin_panel:users"), {"action": "verify_company", "user_id": b_b.pk})
    assert v_resp.status_code == 302
    co_b.refresh_from_db()
    assert co_b.verified_at is not None
    assert AuditLog.objects.filter(action="verify_company", target_id=co_b.pk).exists()

    # Audit CSV export works
    csv_resp = client.get(reverse("admin_panel:dictionaries"), {"export": "audit_csv"})
    assert csv_resp.status_code == 200
    assert "verify_company" in csv_resp.content.decode("utf-8-sig")

    # Kotlin camelCase /api/v1/sync/batch/ idempotency
    op_uid = str(uuid.uuid4())
    payload = {
        "deviceId": "PDA-HARBIN-01",
        "operations": [
            {"operationUid": op_uid, "entity": "Order", "orderNumber": "ORD-M10-A", "operation": "UPDATE", "summary": "Scanned 24 pallets", "clientTsIso": "2026-12-14T00:00:00Z"}
        ],
    }
    sync_url = reverse("api-sync-batch")
    r1 = client.post(sync_url, data=json.dumps(payload), content_type="application/json")
    assert r1.status_code == 200
    assert op_uid in r1.json()["appliedUids"]
    assert r1.json()["results"][0]["duplicate"] is False

    # Re-sending same operationUid is idempotent
    r2 = client.post(sync_url, data=json.dumps(payload), content_type="application/json")
    assert r2.status_code == 200
    assert r2.json()["results"][0]["duplicate"] is True
    assert SyncLog.objects.filter(operation_uid=op_uid).count() == 1


@pytest.mark.django_db
def test_m11_category_edit_and_safe_delete(client, m8_m11_env):
    from catalog.models import Category, Product

    adm = m8_m11_env["adm"]
    client.force_login(adm)
    dict_url = reverse("admin_panel:dictionaries")

    cat = Category.objects.create(code="CAT-EDIT", name_ru="Старое", name_cn="旧分类")
    # Edit category
    resp = client.post(dict_url, {"action": "edit_category", "category_id": cat.pk, "name_ru": "Новое", "name_cn": "新分类"})
    assert resp.status_code == 302
    cat.refresh_from_db()
    assert cat.name_ru == "Новое"
    assert cat.name_cn == "新分类"
    assert AuditLog.objects.filter(action="edit_category", target_id=cat.pk).exists()

    # Delete blocked when linked to a product
    prod = Product.objects.create(supplier_company=adm.company, category=cat, title_ru="Т1", title_cn="品1")
    client.post(dict_url, {"action": "delete_category", "category_id": cat.pk})
    assert Category.objects.filter(pk=cat.pk).exists()

    # Once unused, delete succeeds and writes AuditLog
    prod.delete()
    client.post(dict_url, {"action": "delete_category", "category_id": cat.pk})
    assert not Category.objects.filter(pk=cat.pk).exists()
    assert AuditLog.objects.filter(action="delete_category", target_id=cat.pk).exists()

