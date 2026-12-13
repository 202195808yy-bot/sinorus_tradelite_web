"""M1 (Accounts, 152-FZ Consents, Password Change, Devices & Dual-Client JWT Auth) tests."""
import json
import pytest
from django.urls import reverse

from accounts.models import Company, Consent, Device, Role, User


@pytest.fixture
def m1_users(db):
    r_buyer = Role.objects.create(code=Role.Code.BUYER, name_ru="Покупатель", name_cn="采购商")
    co = Company.objects.create(name_ru="ООО Тест М1", name_cn="测试M1公司", inn="7700123456", country="RU")
    u1 = User.objects.create_user(
        username="m1_user1",
        email="m1_user1@tradelite.test",
        password="OldPassword2026!",
        full_name="Ivan M1",
        role=r_buyer,
        company=co,
    )
    u2 = User.objects.create_user(
        username="m1_user2",
        email="m1_user2@tradelite.test",
        password="OldPassword2026!",
        full_name="Petr M1",
        role=r_buyer,
        company=co,
    )
    c1 = Consent.objects.create(user=u1, purpose="pdn_processing_152fz", doc_version="2026.1")
    d1 = Device.objects.create(user=u1, platform="android", os_version="Android 16", app_version="1.0.0", push_token="tok-1")
    return {"u1": u1, "u2": u2, "c1": c1, "d1": d1}


@pytest.mark.django_db
def test_m1_password_change_keeps_session(client, m1_users):
    u1 = m1_users["u1"]
    client.force_login(u1)

    resp = client.post(
        reverse("accounts:change_password"),
        {
            "old_password": "OldPassword2026!",
            "new_password1": "NewStrongPass2026!",
            "new_password2": "NewStrongPass2026!",
        },
    )
    assert resp.status_code == 302
    u1.refresh_from_db()
    assert u1.check_password("NewStrongPass2026!")
    # Still authenticated after password change
    assert client.get(reverse("accounts:profile")).status_code == 200


@pytest.mark.django_db
def test_m1_consent_toggle_and_device_unbind_isolation(client, m1_users):
    u1, u2, c1, d1 = m1_users["u1"], m1_users["u2"], m1_users["c1"], m1_users["d1"]

    # u2 cannot toggle u1's consent or unbind u1's device
    client.force_login(u2)
    assert client.post(reverse("accounts:toggle_consent", args=[c1.pk])).status_code == 404
    assert client.post(reverse("accounts:unbind_device", args=[d1.pk])).status_code == 404

    # u1 can revoke and restore own consent
    client.force_login(u1)
    assert client.post(reverse("accounts:toggle_consent", args=[c1.pk])).status_code == 302
    c1.refresh_from_db()
    assert c1.revoked_at is not None

    assert client.post(reverse("accounts:toggle_consent", args=[c1.pk])).status_code == 302
    c1.refresh_from_db()
    assert c1.revoked_at is None

    # u1 can unbind own mobile device
    assert client.post(reverse("accounts:unbind_device", args=[d1.pk])).status_code == 302
    assert not Device.objects.filter(pk=d1.pk).exists()


@pytest.mark.django_db
def test_m1_registration_email_and_inn_validation(client, m1_users):
    payload = {
        "username": "fresh_user_m1",
        "email": "m1_user1@tradelite.test",  # duplicate email
        "full_name": "Test",
        "password": "StrongPassword2026!",
        "password_confirm": "StrongPassword2026!",
        "role_code": Role.Code.BUYER,
        "company_name_ru": "ООО Новая",
        "company_name_cn": "新公司",
        "inn": "ABC123",  # invalid non-numeric INN
        "country": Company.Country.RU,
        "consent_pdn": True,
        "consent_crossborder": True,
    }
    resp = client.post(reverse("accounts:register"), payload)
    assert resp.status_code == 200
    assert "email" in resp.context["form"].errors
    assert "inn" in resp.context["form"].errors


@pytest.mark.django_db
def test_m1_dual_client_jwt_login_and_me_patch(client, m1_users):
    login_url = reverse("api-auth-login")

    # Kotlin-style email login
    resp_email = client.post(
        login_url,
        data=json.dumps({"email": "m1_user1@tradelite.test", "password": "OldPassword2026!"}),
        content_type="application/json",
    )
    assert resp_email.status_code == 200
    data = resp_email.json()
    assert data["role"] == Role.Code.BUYER
    assert data["username"] == "m1_user1"
    access = data["access"]

    # PATCH /api/v1/me/ with Bearer JWT
    resp_patch = client.patch(
        reverse("api-me"),
        data=json.dumps({"phone": "+7-999-000-11-22", "locale": User.Locale.ZH}),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {access}",
    )
    assert resp_patch.status_code == 200
    assert resp_patch.json()["locale"] == User.Locale.ZH

    # Wrong password -> 401
    resp_bad = client.post(
        login_url,
        data=json.dumps({"username": "m1_user1", "password": "WrongPassword"}),
        content_type="application/json",
    )
    assert resp_bad.status_code == 401
