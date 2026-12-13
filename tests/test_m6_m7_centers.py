"""M6 (Global Document Center) & M7 (Global Bilingual Chat Center, Glossary Translation & Search) tests."""
from datetime import timedelta
from decimal import Decimal
import pytest
from django.urls import reverse
from django.utils import timezone

from accounts.models import Company, Role, User
from comms.models import Message
from comms.views import TRADE_TEMPLATES
from documents.models import Document, DocumentType
from orders.models import Order
from procurement.models import Offer, Request


@pytest.fixture
def m6_m7_env(db):
    r_buyer = Role.objects.create(code=Role.Code.BUYER, name_ru="Покупатель", name_cn="采购商")
    r_supplier = Role.objects.create(code=Role.Code.SUPPLIER, name_ru="Поставщик", name_cn="供应商")

    co_b = Company.objects.create(name_ru="ООО Покупатель М6", name_cn="买方M6", inn="7700066001", country="RU")
    co_s = Company.objects.create(name_ru="Завод М7", name_cn="工厂M7", inn="9100066001", country="CN")

    buyer = User.objects.create_user(username="m6_buyer", password="Password123!", full_name="Buyer M6", role=r_buyer, company=co_b)
    supplier = User.objects.create_user(username="m7_sup", password="Password123!", full_name="Supplier M7", role=r_supplier, company=co_s)

    today = timezone.localdate()
    rfq = Request.objects.create(number="TR-M67", buyer=buyer, company=co_b, title="Станок", category_code="CAT-1", qty=Decimal("2.000"))
    off = Offer.objects.create(request=rfq, supplier=supplier, supplier_company=co_s, price=Decimal("88000.00"), currency="CNY", moq=Decimal("1.000"), lead_days=10, valid_until=today + timedelta(days=10))
    order = Order.objects.create(number="ORD-M67", request=rfq, offer=off, buyer=buyer, supplier=supplier, buyer_company=co_b, supplier_company=co_s, total_amount=Decimal("88000.00"), currency="CNY")

    dt_inv = DocumentType.objects.create(code="INV-67", name_ru="Инвойс", name_cn="商业发票")
    dt_cert = DocumentType.objects.create(code="CERT-67", name_ru="Сертификат ЕАС", name_cn="海关联盟证书")

    Document.objects.create(order=order, doc_type=dt_inv, file_hash="c" * 64, size_kb=30, status="verified", uploaded_by=supplier)
    Document.objects.create(order=order, doc_type=dt_cert, file_hash="d" * 64, size_kb=45, status="uploaded", expires_at=today + timedelta(days=7), uploaded_by=supplier)

    return {"buyer": buyer, "supplier": supplier, "order": order}


@pytest.mark.django_db
def test_m6_global_document_center_filters(client, m6_m7_env):
    client.force_login(m6_m7_env["buyer"])

    all_resp = client.get(reverse("documents:list"))
    assert all_resp.status_code == 200
    assert all_resp.context["total_docs"] == 2

    exp_resp = client.get(reverse("documents:list"), {"status": "expiring"})
    assert exp_resp.status_code == 200
    assert exp_resp.context["total_docs"] == 1

    ver_resp = client.get(reverse("documents:list"), {"status": "verified", "q": "INV-67"})
    assert ver_resp.status_code == 200
    assert ver_resp.context["total_docs"] == 1


@pytest.mark.django_db
def test_m7_global_chat_center_glossary_translation_and_search(client, m6_m7_env):
    buyer, order = m6_m7_env["buyer"], m6_m7_env["order"]
    client.force_login(buyer)

    # Before sending messages, order appears in quick-start orders_without_chat
    list_before = client.get(reverse("comms:chats"))
    assert list_before.status_code == 200
    assert len(list_before.context["orders_without_chat"]) == 1

    # Send standard trade template -> real RU->ZH translation applied (no "[Auto ...]" prefix)
    tpl = TRADE_TEMPLATES[0]
    post_resp = client.post(
        reverse("orders:chat", args=[order.pk]),
        {"src_lang": "ru-RU", "dst_lang": "zh-CN", "body_original": tpl["ru"]},
    )
    assert post_resp.status_code == 302
    msg = Message.objects.get(thread__order=order)
    assert msg.body_translated == tpl["cn"]

    # Now order appears in active threads on M7 chat list
    list_after = client.get(reverse("comms:chats"), {"q": "ORD-M67"})
    assert list_after.status_code == 200
    assert len(list_after.context["threads"]) == 1

    # In-thread message search filters correctly
    chat_hit = client.get(reverse("orders:chat", args=[order.pk]), {"q": "装箱单"})
    assert chat_hit.status_code == 200
    assert chat_hit.context["chat_messages"].count() == 1
