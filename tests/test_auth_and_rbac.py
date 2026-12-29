"""Authentication (login/register/logout/profile) and RBAC (R1..R6) tests."""
import pytest
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import reverse

from accounts.models import Company, Consent, Role, User
from core.permissions import has_role, role_required

ALL_ROLES = [
    (Role.Code.BUYER, "Покупатель", "采购商"),
    (Role.Code.SUPPLIER, "Поставщик", "供应商"),
    (Role.Code.LOGISTICS, "Логистический оператор", "物流服务商"),
    (Role.Code.CUSTOMS, "Таможенный представитель", "报关代理"),
    (Role.Code.FINANCE, "Финансовый специалист", "财务专员"),
    (Role.Code.ADMIN, "Администратор платформы", "平台管理员"),
]


@pytest.fixture
def role_users(db):
    """Create all 6 roles (R1..R6) and one user per role."""
    company = Company.objects.create(
        name_ru="ООО Тест Трейд",
        name_cn="测试贸易有限公司",
        inn="7701234567",
        country=Company.Country.RU,
    )
    users = {}
    for code, name_ru, name_cn in ALL_ROLES:
        role = Role.objects.create(code=code, name_ru=name_ru, name_cn=name_cn)
        users[code] = User.objects.create_user(
            username=f"user_{code}",
            email=f"{code}@tradelite.test",
            password="TradeLite2026!",
            full_name=f"Demo {code}",
            role=role,
            company=company,
        )
    return users


@pytest.mark.django_db
@pytest.mark.parametrize("role_code", [r[0] for r in ALL_ROLES])
def test_all_roles_login_profile_and_logout(client, role_users, role_code):
    user = role_users[role_code]

    # Login via POST
    resp = client.post(
        reverse("accounts:login"),
        {"username": user.username, "password": "TradeLite2026!"},
    )
    assert resp.status_code == 302
    assert resp.url == reverse("core:dashboard")

    # Dashboard and profile accessible
    assert client.get(reverse("core:dashboard")).status_code == 200
    profile_resp = client.get(reverse("accounts:profile"))
    assert profile_resp.status_code == 200
    assert user.company.name_ru.encode() in profile_resp.content

    # Logout via POST
    logout_resp = client.post(reverse("accounts:logout"))
    assert logout_resp.status_code == 302
    assert logout_resp.url == reverse("accounts:login")

    # Protected page now redirects to login
    after_logout = client.get(reverse("core:dashboard"))
    assert after_logout.status_code == 302
    assert reverse("accounts:login") in after_logout.url


@pytest.mark.django_db
def test_company_registration_and_validation(client):
    register_url = reverse("accounts:register")
    payload = {
        "username": "new_buyer_co",
        "email": "new@buyer.ru",
        "full_name": "Иван Петров",
        "password": "StrongPassword123!",
        "password_confirm": "StrongPassword123!",
        "role_code": Role.Code.BUYER,
        "company_name_ru": "ООО Волга Импорт",
        "company_name_cn": "伏尔加进口有限公司",
        "inn": "7709998877",
        "country": Company.Country.RU,
        "consent_pdn": True,
        "consent_crossborder": True,
    }
    resp = client.post(register_url, payload)
    assert resp.status_code == 302
    assert resp.url == reverse("core:dashboard")

    user = User.objects.get(username="new_buyer_co")
    assert user.role_code == Role.Code.BUYER
    assert user.company.inn == "7709998877"
    assert Consent.objects.filter(user=user).count() == 2

    # Logout and verify duplicate username & INN are rejected cleanly (200 with form errors, no 500)
    client.post(reverse("accounts:logout"))
    dup_resp = client.post(register_url, payload)
    assert dup_resp.status_code == 200
    assert "username" in dup_resp.context["form"].errors
    assert "inn" in dup_resp.context["form"].errors

    # Verify password mismatch validation
    mismatch_payload = {**payload, "username": "other_user", "inn": "7709998878", "password_confirm": "Different123!"}
    mismatch_resp = client.post(register_url, mismatch_payload)
    assert mismatch_resp.status_code == 200
    assert "password_confirm" in mismatch_resp.context["form"].errors


@pytest.mark.django_db
def test_profile_update(client, role_users):
    user = role_users[Role.Code.BUYER]
    client.force_login(user)
    resp = client.post(
        reverse("accounts:profile"),
        {
            "full_name": "Иван Обновлённый",
            "email": "updated@tradelite.test",
            "phone": "+7-900-111-22-33",
            "locale": User.Locale.ZH,
        },
    )
    assert resp.status_code == 302
    user.refresh_from_db()
    assert user.full_name == "Иван Обновлённый"
    assert user.phone == "+7-900-111-22-33"
    assert user.locale == User.Locale.ZH


@pytest.mark.django_db
@pytest.mark.parametrize(
    "url_name,allowed_roles",
    [
        ("admin_panel:users", {Role.Code.ADMIN}),
        ("admin_panel:dictionaries", {Role.Code.ADMIN}),
        ("procurement:create", {Role.Code.BUYER}),
        ("catalog:create", {Role.Code.SUPPLIER}),
        ("finance:payments", {Role.Code.BUYER, Role.Code.SUPPLIER, Role.Code.FINANCE, Role.Code.ADMIN}),
        ("finance:analytics", {Role.Code.BUYER, Role.Code.SUPPLIER, Role.Code.FINANCE, Role.Code.ADMIN}),
        ("catalog:list", {Role.Code.BUYER, Role.Code.SUPPLIER, Role.Code.ADMIN}),
        ("logistics:list", {Role.Code.BUYER, Role.Code.SUPPLIER, Role.Code.LOGISTICS, Role.Code.CUSTOMS, Role.Code.ADMIN}),
    ],
)
def test_rbac_mixin_matrix_returns_403_on_unauthorized(client, role_users, url_name, allowed_roles):
    url = reverse(url_name)
    for role_code, user in role_users.items():
        client.force_login(user)
        resp = client.get(url)
        if role_code in allowed_roles:
            assert resp.status_code == 200, f"{role_code} should access {url_name}"
        else:
            assert resp.status_code == 403, f"{role_code} should get 403 on {url_name}"


@pytest.mark.django_db
def test_role_required_decorator_and_has_role(role_users):
    @role_required(Role.Code.FINANCE, Role.Code.ADMIN)
    def sample_view(request):
        return HttpResponse("ok")

    rf = RequestFactory()

    # Anonymous -> 302 redirect to login
    from django.contrib.auth.models import AnonymousUser
    anon_req = rf.get("/finance/custom/")
    anon_req.user = AnonymousUser()
    anon_resp = sample_view(anon_req)
    assert anon_resp.status_code == 302
    assert reverse("accounts:login") in anon_resp.url
    assert not has_role(anon_req.user, Role.Code.FINANCE)

    # Disallowed role -> PermissionDenied (403)
    buyer_req = rf.get("/finance/custom/")
    buyer_req.user = role_users[Role.Code.BUYER]
    assert not has_role(buyer_req.user, Role.Code.FINANCE, Role.Code.ADMIN)
    with pytest.raises(PermissionDenied):
        sample_view(buyer_req)

    # Allowed role -> 200
    finance_req = rf.get("/finance/custom/")
    finance_req.user = role_users[Role.Code.FINANCE]
    assert has_role(finance_req.user, Role.Code.FINANCE, Role.Code.ADMIN)
    assert sample_view(finance_req).status_code == 200
