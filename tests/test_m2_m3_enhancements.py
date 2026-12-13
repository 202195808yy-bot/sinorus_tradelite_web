"""M2/M3 refinement tests: product delete/sort/mine, offer scoring, expiry guard, CSV export, RFQ cancel, and supplier notification."""
from datetime import timedelta
from decimal import Decimal
import pytest
from django.urls import reverse
from django.utils import timezone

from accounts.models import Company, Role, User
from catalog.models import Category, Product
from comms.models import Notification
from orders.models import Order
from procurement.models import Offer, Request


@pytest.fixture
def m2_m3_env(db):
    r_buyer = Role.objects.create(code=Role.Code.BUYER, name_ru="Покупатель", name_cn="采购商")
    r_supplier = Role.objects.create(code=Role.Code.SUPPLIER, name_ru="Поставщик", name_cn="供应商")

    co_b1 = Company.objects.create(name_ru="ООО Покупатель 1", name_cn="买方1", inn="7700088001", country="RU")
    co_b2 = Company.objects.create(name_ru="ООО Покупатель 2", name_cn="买方2", inn="7700088002", country="RU")
    co_s1 = Company.objects.create(name_ru="Завод С1", name_cn="工厂S1", inn="9100088001", country="CN")
    co_s2 = Company.objects.create(name_ru="Завод С2", name_cn="工厂S2", inn="9100088002", country="CN")

    b1 = User.objects.create_user(username="m3_b1", password="Password123!", full_name="Buyer 1", role=r_buyer, company=co_b1)
    b2 = User.objects.create_user(username="m3_b2", password="Password123!", full_name="Buyer 2", role=r_buyer, company=co_b2)
    s1 = User.objects.create_user(username="m3_s1", password="Password123!", full_name="Sup 1", role=r_supplier, company=co_s1)
    s2 = User.objects.create_user(username="m3_s2", password="Password123!", full_name="Sup 2", role=r_supplier, company=co_s2)

    cat = Category.objects.create(code="CAT-M2", name_ru="Подшипники", name_cn="轴承")
    p1 = Product.objects.create(supplier_company=co_s1, category=cat, title_ru="Подшипник A", title_cn="轴承A", hs_code="8482100000", moq=Decimal("50.000"))
    p2 = Product.objects.create(supplier_company=co_s2, category=cat, title_ru="Подшипник B", title_cn="轴承B", hs_code="8482100001", moq=Decimal("10.000"))

    return {"b1": b1, "b2": b2, "s1": s1, "s2": s2, "p1": p1, "p2": p2}


@pytest.mark.django_db
def test_m2_catalog_mine_sort_and_delete_ownership(client, m2_m3_env):
    s1, s2, p1 = m2_m3_env["s1"], m2_m3_env["s2"], m2_m3_env["p1"]

    client.force_login(s1)
    resp = client.get(reverse("catalog:list"), {"mine": "1", "sort": "moq_asc"})
    assert resp.status_code == 200
    assert resp.context["total_products"] == 1
    assert list(resp.context["products"])[0].pk == p1.pk

    # s2 cannot delete s1's product
    client.force_login(s2)
    assert client.post(reverse("catalog:delete", args=[p1.pk])).status_code == 403

    # s1 deletes own product
    client.force_login(s1)
    assert client.post(reverse("catalog:delete", args=[p1.pk])).status_code == 302
    assert not Product.objects.filter(pk=p1.pk).exists()


@pytest.mark.django_db
def test_m3_offer_scoring_expiry_guard_csv_and_notification(client, m2_m3_env):
    b1, s1, s2 = m2_m3_env["b1"], m2_m3_env["s1"], m2_m3_env["s2"]
    today = timezone.localdate()

    rfq = Request.objects.create(
        number="TR-M3-SCORE",
        buyer=b1,
        company=b1.company,
        title="Подшипники 500",
        category_code="CAT-M2",
        qty=Decimal("500.000"),
        target_price=Decimal("50000.00"),
        currency="CNY",
        status=Request.Status.QUOTED,
    )
    # Expired cheap offer
    expired_off = Offer.objects.create(
        request=rfq,
        supplier=s2,
        supplier_company=s2.company,
        price=Decimal("40000.00"),
        currency="CNY",
        moq=Decimal("100.000"),
        lead_days=10,
        valid_until=today - timedelta(days=1),
    )
    # Valid offer
    valid_off = Offer.objects.create(
        request=rfq,
        supplier=s1,
        supplier_company=s1.company,
        price=Decimal("48000.00"),
        currency="CNY",
        moq=Decimal("100.000"),
        lead_days=5,
        valid_until=today + timedelta(days=10),
    )

    client.force_login(b1)
    offers_url = reverse("procurement:offers", args=[rfq.pk])

    # Weighted score sort works & computes target_diff_pct
    cmp_resp = client.get(offers_url, {"sort": "score"})
    assert cmp_resp.status_code == 200
    offers = cmp_resp.context["offers"]
    assert all(hasattr(o, "score") for o in offers)
    valid_ctx = next(o for o in offers if o.pk == valid_off.pk)
    assert valid_ctx.target_diff_pct == -4.0

    # CSV export works
    csv_resp = client.get(offers_url, {"export": "csv"})
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp["Content-Type"]
    assert "TR-M3-SCORE" in csv_resp.content.decode("utf-8-sig")

    # Cannot accept expired offer
    exp_resp = client.post(offers_url, {"action": "accept_offer", "offer_id": expired_off.pk})
    assert exp_resp.status_code == 302
    assert not Order.objects.filter(request=rfq).exists()

    # Accepting valid offer creates Order + Notification for winning supplier s1
    ok_resp = client.post(offers_url, {"action": "accept_offer", "offer_id": valid_off.pk})
    assert ok_resp.status_code == 302
    order = Order.objects.get(request=rfq)
    assert Notification.objects.filter(user=s1, order=order, ntype="offer_accepted").exists()


@pytest.mark.django_db
def test_m3_rfq_cancel_and_ownership(client, m2_m3_env):
    b1, b2, s1 = m2_m3_env["b1"], m2_m3_env["b2"], m2_m3_env["s1"]
    today = timezone.localdate()

    rfq = Request.objects.create(
        number="TR-M3-CANCEL",
        buyer=b1,
        company=b1.company,
        title="Отменяемый запрос",
        category_code="CAT-M2",
        qty=Decimal("100.000"),
        status=Request.Status.QUOTED,
    )
    off = Offer.objects.create(
        request=rfq,
        supplier=s1,
        supplier_company=s1.company,
        price=Decimal("20000.00"),
        currency="CNY",
        moq=Decimal("10.000"),
        lead_days=7,
        valid_until=today + timedelta(days=5),
    )

    cancel_url = reverse("procurement:cancel", args=[rfq.pk])

    # Other buyer company cannot cancel b1's RFQ
    client.force_login(b2)
    assert client.post(cancel_url).status_code == 403

    # Owning buyer cancels RFQ -> marks RFQ cancelled and open offers rejected
    client.force_login(b1)
    assert client.post(cancel_url).status_code == 302
    rfq.refresh_from_db()
    off.refresh_from_db()
    assert rfq.status == Request.Status.CANCELLED
    assert off.status == Offer.Status.REJECTED
