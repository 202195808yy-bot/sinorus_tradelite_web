"""Pytest / Django unit tests for SinoRus TradeLite models and RBAC."""
from decimal import Decimal
import pytest
from django.db import IntegrityError
from django.urls import reverse

from accounts.models import Company, Role, User
from procurement.models import Request


@pytest.mark.django_db
def test_rfq_positive_qty_constraint():
    role = Role.objects.create(code="buyer", name_ru="Покупатель", name_cn="采购商")
    company = Company.objects.create(name_ru="Тест", name_cn="测试", country="RU")
    user = User.objects.create_user(username="u1", password="Password123!", full_name="Test", role=role, company=company)
    with pytest.raises(IntegrityError):
        Request.objects.create(
            number="TR-NEG-1",
            buyer=user,
            company=company,
            title="Invalid Qty",
            category_code="CAT-01",
            qty=Decimal("-5.000"),
        )


@pytest.mark.django_db
def test_admin_panel_requires_admin_role(client):
    role = Role.objects.create(code="buyer", name_ru="Покупатель", name_cn="采购商")
    user = User.objects.create_user(username="u_buyer", password="Password123!", full_name="Buyer", role=role)
    client.force_login(user)
    resp = client.get(reverse("admin_panel:users"))
    assert resp.status_code == 403
