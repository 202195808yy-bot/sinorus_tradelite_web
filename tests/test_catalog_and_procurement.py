"""End-to-end tests for Batch A (Pre-sales): Catalog + Procurement (RFQ & Offer Comparison)."""
from datetime import timedelta
from decimal import Decimal
import pytest
from django.urls import reverse
from django.utils import timezone

from accounts.models import Company, Role, User
from catalog.models import Category, Product
from orders.models import Order, OrderStage
from procurement.models import Offer, Request


@pytest.fixture
def presales_env(db):
    r_buyer = Role.objects.create(code=Role.Code.BUYER, name_ru="Покупатель", name_cn="采购商")
    r_supplier = Role.objects.create(code=Role.Code.SUPPLIER, name_ru="Поставщик", name_cn="供应商")

    co_buyer = Company.objects.create(name_ru="ООО Покупатель", name_cn="买方公司", inn="7700000001", country="RU")
    co_sup1 = Company.objects.create(name_ru="Поставщик А", name_cn="供应商A", inn="9100000001", country="CN")
    co_sup2 = Company.objects.create(name_ru="Поставщик Б", name_cn="供应商B", inn="9100000002", country="CN")

    buyer = User.objects.create_user(username="b1", password="Password123!", full_name="Buyer 1", role=r_buyer, company=co_buyer)
    sup1 = User.objects.create_user(username="s1", password="Password123!", full_name="Supplier 1", role=r_supplier, company=co_sup1)
    sup2 = User.objects.create_user(username="s2", password="Password123!", full_name="Supplier 2", role=r_supplier, company=co_sup2)

    cat = Category.objects.create(code="CAT-TEX", name_ru="Текстиль", name_cn="纺织品")
    return {"buyer": buyer, "sup1": sup1, "sup2": sup2, "cat": cat}


@pytest.mark.django_db
def test_catalog_crud_filter_and_ownership(client, presales_env):
    sup1, sup2, buyer, cat = presales_env["sup1"], presales_env["sup2"], presales_env["buyer"], presales_env["cat"]

    # Supplier 1 validates moq > 0
    client.force_login(sup1)
    bad = client.post(
        reverse("catalog:create"),
        {"category": cat.pk, "title_ru": "Ткань", "title_cn": "面料", "hs_code": "5208110000", "unit": "м", "moq": "-10"},
    )
    assert bad.status_code == 200
    assert "moq" in bad.context["form"].errors

    # Supplier 1 creates product cleanly
    ok = client.post(
        reverse("catalog:create"),
        {"category": cat.pk, "title_ru": "Хлопковая ткань", "title_cn": "纯棉面料", "hs_code": "5208110000", "unit": "м", "moq": "100.000", "ref_currency": "CNY"},
    )
    assert ok.status_code == 302
    product = Product.objects.get(hs_code="5208110000")
    assert product.supplier_company == sup1.company

    # Supplier 2 cannot edit Supplier 1's product (403)
    client.force_login(sup2)
    assert client.get(reverse("catalog:edit", args=[product.pk])).status_code == 403

    # Buyer can search & filter catalog and launch pre-filled RFQ
    client.force_login(buyer)
    resp = client.get(reverse("catalog:list"), {"q": "520811", "category": "CAT-TEX"})
    assert resp.status_code == 200
    assert "Хлопковая ткань".encode() in resp.content

    prefill_resp = client.get(reverse("procurement:create"), {"product": product.pk})
    assert prefill_resp.status_code == 200
    assert prefill_resp.context["form"].initial["title"] == "Хлопковая ткань"
    assert prefill_resp.context["form"].initial["category_code"] == "CAT-TEX"


@pytest.mark.django_db
def test_rfq_offer_compare_and_order_conversion(client, presales_env):
    buyer, sup1, sup2 = presales_env["buyer"], presales_env["sup1"], presales_env["sup2"]
    today = timezone.localdate()

    # Buyer validation check (qty_min > qty_max rejected cleanly)
    client.force_login(buyer)
    bad_rfq = client.post(
        reverse("procurement:create"),
        {
            "title": "Партия ткани",
            "category_code": "CAT-TEX",
            "qty": "500",
            "qty_min": "800",
            "qty_max": "400",
            "unit": "м",
            "currency": "CNY",
            "incoterms": "FOB",
        },
    )
    assert bad_rfq.status_code == 200
    assert "qty_max" in bad_rfq.context["form"].errors

    # Buyer creates RFQ
    rfq_resp = client.post(
        reverse("procurement:create"),
        {
            "title": "Партия ткани",
            "category_code": "CAT-TEX",
            "qty": "1000",
            "qty_min": "500",
            "qty_max": "1500",
            "unit": "м",
            "target_price": "50000.00",
            "currency": "CNY",
            "incoterms": "FOB",
            "deadline": (today + timedelta(days=10)).isoformat(),
        },
    )
    assert rfq_resp.status_code == 302
    rfq = Request.objects.get(title="Партия ткани")
    assert rfq.status == Request.Status.OPEN

    offers_url = reverse("procurement:offers", args=[rfq.pk])

    # Supplier 1 submits offer (higher price, faster lead time)
    client.force_login(sup1)
    r1 = client.post(
        offers_url,
        {"price": "51000.00", "currency": "CNY", "moq": "500", "lead_days": 7, "incoterms": "FOB", "valid_until": (today + timedelta(days=15)).isoformat()},
    )
    assert r1.status_code == 302
    rfq.refresh_from_db()
    assert rfq.status == Request.Status.QUOTED

    # Supplier 2 submits competing offer (lower price, slower lead time)
    client.force_login(sup2)
    r2 = client.post(
        offers_url,
        {"price": "47500.00", "currency": "CNY", "moq": "500", "lead_days": 14, "incoterms": "FOB", "valid_until": (today + timedelta(days=15)).isoformat()},
    )
    assert r2.status_code == 302

    # Buyer compares offers (verify best_price & best_lead_days)
    client.force_login(buyer)
    cmp_resp = client.get(offers_url, {"sort": "price"})
    assert cmp_resp.status_code == 200
    assert cmp_resp.context["best_price"] == Decimal("47500.00")
    assert cmp_resp.context["best_lead_days"] == 7

    cheapest = Offer.objects.get(request=rfq, price=Decimal("47500.00"))
    other = Offer.objects.get(request=rfq, price=Decimal("51000.00"))

    # Buyer accepts cheapest offer -> creates Order + 7 OrderStages & rejects competing offer
    acc_resp = client.post(offers_url, {"action": "accept_offer", "offer_id": cheapest.pk})
    assert acc_resp.status_code == 302
    order = Order.objects.get(request=rfq)
    assert order.offer == cheapest
    assert order.total_amount == Decimal("47500.00")
    assert OrderStage.objects.filter(order=order).count() == 7

    cheapest.refresh_from_db()
    other.refresh_from_db()
    rfq.refresh_from_db()
    assert cheapest.status == Offer.Status.ACCEPTED
    assert other.status == Offer.Status.REJECTED
    assert rfq.status == Request.Status.CONFIRMED

    # Guard: duplicate accept redirects cleanly without crashing
    dup_acc = client.post(offers_url, {"action": "accept_offer", "offer_id": cheapest.pk})
    assert dup_acc.status_code == 302
    assert Order.objects.filter(request=rfq).count() == 1

    # Guard: supplier cannot submit new offer on confirmed RFQ
    client.force_login(sup1)
    late_offer = client.post(
        offers_url,
        {"price": "45000.00", "currency": "CNY", "moq": "500", "lead_days": 5, "incoterms": "FOB", "valid_until": (today + timedelta(days=15)).isoformat()},
    )
    assert late_offer.status_code == 302
    assert Offer.objects.filter(request=rfq).count() == 2
