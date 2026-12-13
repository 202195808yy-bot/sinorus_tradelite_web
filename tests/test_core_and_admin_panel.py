"""End-to-end tests for Batch E (Control Plane): Dashboard, Global Search, and Admin Panel."""
from datetime import timedelta
from decimal import Decimal
import pytest
from django.urls import reverse
from django.utils import timezone

from accounts.models import Company, Role, User
from admin_panel.models import AuditLog
from catalog.models import Category, Product
from documents.models import DocumentType
from finance.models import Payment
from logistics.models import Shipment
from orders.models import Order
from procurement.models import Offer, Request


@pytest.fixture
def control_env(db):
    r_admin = Role.objects.create(code=Role.Code.ADMIN, name_ru="Админ", name_cn="管理员")
    r_buyer = Role.objects.create(code=Role.Code.BUYER, name_ru="Покупатель", name_cn="采购商")
    r_logistics = Role.objects.create(code=Role.Code.LOGISTICS, name_ru="Логистика", name_cn="物流")

    co_ru = Company.objects.create(name_ru="ООО Альфа", name_cn="阿尔法贸易", inn="7700044441", country="RU")
    co_cn = Company.objects.create(name_ru="Шэньчжэнь Тех", name_cn="深圳科技", inn="9100044441", country="CN")

    admin_u = User.objects.create_user(username="adm1", password="Password123!", full_name="Admin 1", role=r_admin, company=co_ru)
    buyer_u = User.objects.create_user(username="buy1", password="Password123!", full_name="Buyer 1", role=r_buyer, company=co_ru)
    log_u = User.objects.create_user(username="log1", password="Password123!", full_name="Logistics 1", role=r_logistics, company=co_ru)

    today = timezone.localdate()
    cat = Category.objects.create(code="CAT-EL", name_ru="Электроника", name_cn="电子产品")
    Product.objects.create(supplier_company=co_cn, category=cat, title_ru="Контроллер XYZ", title_cn="XYZ控制器", hs_code="8542310000", moq=Decimal("10.000"))

    rfq = Request.objects.create(number="TR-XYZ-1", buyer=buyer_u, company=co_ru, title="Контроллер XYZ", category_code="CAT-EL", qty=Decimal("50.000"), status=Request.Status.CONFIRMED)
    offer = Offer.objects.create(request=rfq, supplier=admin_u, supplier_company=co_cn, price=Decimal("75000.00"), currency="CNY", moq=Decimal("10.000"), lead_days=8, valid_until=today + timedelta(days=10), status=Offer.Status.ACCEPTED)
    order = Order.objects.create(number="ORD-XYZ-1", request=rfq, offer=offer, buyer=buyer_u, supplier=admin_u, buyer_company=co_ru, supplier_company=co_cn, total_amount=Decimal("75000.00"), currency="CNY")
    Shipment.objects.create(order=order, number="PL-XYZ-1", carrier=co_ru, tracking_no="TRK-XYZ-99", created_by=log_u, status="in_transit")
    Payment.objects.create(order=order, number="INV-XYZ-1", amount=Decimal("75000.00"), currency="CNY", status=Payment.Status.PENDING)

    return {"admin": admin_u, "buyer": buyer_u, "logistics": log_u, "roles": {"admin": r_admin, "buyer": r_buyer, "logistics": r_logistics}}


@pytest.mark.django_db
def test_dashboard_and_role_aware_global_search(client, control_env):
    # Buyer sees dashboard KPIs and full commercial search hits
    client.force_login(control_env["buyer"])
    dash = client.get(reverse("core:dashboard"))
    assert dash.status_code == 200
    assert dash.context["active_orders"] == 1
    assert dash.context["active_shipments"] == 1
    assert dash.context["pending_payments"] == Decimal("75000.00")

    s_buyer = client.get(reverse("core:search"), {"q": "XYZ"})
    assert s_buyer.status_code == 200
    assert s_buyer.context["orders"].count() == 1
    assert s_buyer.context["shipments"].count() == 1
    assert s_buyer.context["rfqs"].count() == 1
    assert s_buyer.context["products"].count() == 1
    assert s_buyer.context["payments"].count() == 1

    # Logistics search only returns orders & shipments (commercial modules hidden)
    client.force_login(control_env["logistics"])
    s_log = client.get(reverse("core:search"), {"q": "XYZ"})
    assert s_log.status_code == 200
    assert s_log.context["orders"].count() == 1
    assert s_log.context["shipments"].count() == 1
    assert s_log.context["rfqs"].count() == 0
    assert s_log.context["products"].count() == 0
    assert s_log.context["payments"].count() == 0


@pytest.mark.django_db
def test_admin_panel_users_dictionaries_and_audit(client, control_env):
    admin_u = control_env["admin"]
    buyer_u = control_env["buyer"]
    roles = control_env["roles"]
    users_url = reverse("admin_panel:users")
    dict_url = reverse("admin_panel:dictionaries")

    # Non-admin blocked with 403
    client.force_login(buyer_u)
    assert client.get(users_url).status_code == 403
    assert client.get(dict_url).status_code == 403

    client.force_login(admin_u)
    assert client.get(users_url).status_code == 200

    # Last admin cannot be demoted
    client.post(users_url, {"action": "change_role", "user_id": admin_u.pk, "role_id": roles["buyer"].pk})
    admin_u.refresh_from_db()
    assert admin_u.role_code == Role.Code.ADMIN

    # Admin cannot deactivate themselves
    client.post(users_url, {"action": "toggle_active", "user_id": admin_u.pk})
    admin_u.refresh_from_db()
    assert admin_u.is_active is True

    # Admin changes buyer role -> AuditLog created
    client.post(users_url, {"action": "change_role", "user_id": buyer_u.pk, "role_id": roles["logistics"].pk})
    buyer_u.refresh_from_db()
    assert buyer_u.role_code == Role.Code.LOGISTICS
    assert AuditLog.objects.filter(action="change_role", target_id=buyer_u.pk).exists()

    # Admin blocks and unblocks user -> AuditLog created
    client.post(users_url, {"action": "toggle_active", "user_id": buyer_u.pk})
    buyer_u.refresh_from_db()
    assert buyer_u.is_active is False
    assert AuditLog.objects.filter(action="toggle_active", target_id=buyer_u.pk).exists()

    # Admin creates new DocumentType & Category on P-24 -> AuditLog created
    client.post(dict_url, {"action": "add_doc_type", "code": "PHYTO", "name_ru": "Фитосанитарный сертификат", "name_cn": "植物检疫证书", "is_required": "on"})
    assert DocumentType.objects.filter(code="PHYTO", is_required=True).exists()
    assert AuditLog.objects.filter(action="create_doc_type").exists()

    client.post(dict_url, {"action": "add_category", "code": "CAT-99", "name_ru": "Запчасти", "name_cn": "零配件"})
    assert Category.objects.filter(code="CAT-99").exists()
    assert AuditLog.objects.filter(action="create_category").exists()
