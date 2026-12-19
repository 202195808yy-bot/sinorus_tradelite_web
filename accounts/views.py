from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView, LogoutView
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone, translation
from django.views import View
from rest_framework_simplejwt.tokens import RefreshToken

from admin_panel.models import AuditLog
from comms.models import Notification
from core.permissions import check_consent_blocked
from core.views import LOCALE_TO_DJANGO_LANG
from .auth_security import (
    OTP_TTL_SECONDS,
    generate_company_invite_code,
    get_client_ip,
    issue_otp,
    switch_user_organization,
    verify_otp,
)
from .forms import (
    CompanyProfileForm,
    CompanyRegisterForm,
    JoinCompanyRegisterForm,
    LoginForm,
    ProfileForm,
    TradeLitePasswordChangeForm,
)
from .models import Company, Consent, Device, Role, User, UserOrganization

ROLE_DEFAULTS = {
    Role.Code.BUYER: ("Покупатель", "采购商"),
    Role.Code.SUPPLIER: ("Поставщик", "供应商"),
    Role.Code.LOGISTICS: ("Логистический оператор", "物流服务商"),
    Role.Code.CUSTOMS: ("Таможенный представитель", "报关代理"),
    Role.Code.FINANCE: ("Финансовый специалист", "财务专员"),
    Role.Code.ADMIN: ("Администратор платформы", "平台管理员"),
}


def _apply_user_language(request, response, user_locale: str):
    django_lang = LOCALE_TO_DJANGO_LANG.get(user_locale, "ru")
    translation.activate(django_lang)
    request.session["_language"] = django_lang
    response.set_cookie(settings.LANGUAGE_COOKIE_NAME, django_lang, max_age=365 * 24 * 3600, samesite="Lax")
    return response


class UserLoginView(LoginView):
    """P-02: User login page (username/email + password or OTP, rate-limited, issues JWT)."""
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        refresh = RefreshToken.for_user(self.request.user)
        self.request.session["jwt_access"] = str(refresh.access_token)
        self.request.session["jwt_refresh"] = str(refresh)
        return _apply_user_language(self.request, response, self.request.user.locale)


class WebOtpRequestView(View):
    """P-02 sub-action: request a 6-digit one-time verification code for Web login."""

    def post(self, request):
        identifier = (request.POST.get("identifier") or request.POST.get("username") or "").strip()
        if not identifier:
            return JsonResponse(
                {"detail": "Укажите логин или рабочий email. / 请输入用户名或工作邮箱。"},
                status=400,
            )
        user, code, err, http_code = issue_otp(identifier, get_client_ip(request))
        if err:
            return JsonResponse({"detail": err, "locked": http_code == 429}, status=http_code)
        payload = {
            "detail": f"Одноразовый код отправлен на {user.email or user.username} (5 мин). / 一次性验证码已发送至 {user.email or user.username}（5 分钟有效）。",
            "expires_in": OTP_TTL_SECONDS,
        }
        import os
        if settings.DEBUG or os.getenv("ALLOW_DEMO_OTP", "True").lower() == "true":
            payload["demo_otp"] = code
        return JsonResponse(payload, status=200)


class WebOtpVerifyView(View):
    """P-02 sub-action: verify 6-digit OTP, log in Web session, and issue JWT."""

    def post(self, request):
        identifier = (request.POST.get("identifier") or request.POST.get("username") or "").strip()
        otp_code = (request.POST.get("otp_code") or "").strip()
        user, err, http_code = verify_otp(identifier, otp_code, get_client_ip(request))
        if err:
            messages.error(request, err)
            return redirect(f"{reverse('accounts:login')}?tab=otp&id={identifier}")
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        refresh = RefreshToken.for_user(user)
        request.session["jwt_access"] = str(refresh.access_token)
        request.session["jwt_refresh"] = str(refresh)
        messages.success(request, "Вход по одноразовому коду выполнен (JWT выдан). / 一次性验证码登录成功（已签发 JWT 令牌）。")
        response = redirect("core:dashboard")
        return _apply_user_language(request, response, user.locale)


class UserLogoutView(LogoutView):
    """POST-only logout with confirmation message."""

    def dispatch(self, request, *args, **kwargs):
        if request.method == "POST" and request.user.is_authenticated:
            messages.info(request, "Вы вышли из системы. / 您已安全退出。")
        return super().dispatch(request, *args, **kwargs)


class CompanyRegisterView(View):
    """P-03: Company registration (new company OR join existing company by HMAC invite code) + 152-FZ consents."""
    template_name = "accounts/register.html"

    def get(self, request):
        if request.user.is_authenticated:
            return redirect("core:dashboard")
        mode = request.GET.get("mode", "new")
        if mode not in ("new", "join"):
            mode = "new"
        return render(
            request,
            self.template_name,
            {
                "form": CompanyRegisterForm(),
                "join_form": JoinCompanyRegisterForm(initial={"invite_code": request.GET.get("code", "")}),
                "active_mode": mode,
            },
        )

    @transaction.atomic
    def post(self, request):
        if request.user.is_authenticated:
            return redirect("core:dashboard")
        mode = request.POST.get("mode", "new")

        if mode == "join":
            join_form = JoinCompanyRegisterForm(request.POST)
            if not join_form.is_valid():
                return render(
                    request,
                    self.template_name,
                    {"form": CompanyRegisterForm(), "join_form": join_form, "active_mode": "join"},
                )
            data = join_form.cleaned_data
            company = join_form.matched_company
            name_ru, name_cn = ROLE_DEFAULTS.get(data["role_code"], (data["role_code"], data["role_code"]))
            role, _ = Role.objects.get_or_create(
                code=data["role_code"],
                defaults={"name_ru": name_ru, "name_cn": name_cn},
            )
            user = User.objects.create_user(
                username=data["username"],
                email=data["email"],
                password=data["password"],
                full_name=data["full_name"],
                role=role,
                company=company,
            )
            UserOrganization.objects.get_or_create(
                user=user, company=company, defaults={"role": role, "is_primary": True}
            )
            Consent.objects.create(user=user, purpose="pdn_processing_152fz", doc_version="2026.1")
            Consent.objects.create(user=user, purpose="crossborder_deal_exchange", doc_version="2026.1")
            AuditLog.objects.create(
                actor=user,
                action="employee_joined_company",
                target_model="Company",
                target_id=company.pk,
                details={"company_ru": company.name_ru, "role": role.code},
                ip_address=request.META.get("REMOTE_ADDR") or None,
            )
            login(request, user)
            refresh = RefreshToken.for_user(user)
            request.session["jwt_access"] = str(refresh.access_token)
            request.session["jwt_refresh"] = str(refresh)
            messages.success(
                request,
                f"Вы успешно присоединились к компании «{company.name_ru}» ({role.name_ru}). / "
                f"已成功加入企业「{company.name_cn or company.name_ru}」（{role.name_cn}）。",
            )
            return redirect("core:dashboard")

        form = CompanyRegisterForm(request.POST)
        if not form.is_valid():
            return render(
                request,
                self.template_name,
                {"form": form, "join_form": JoinCompanyRegisterForm(), "active_mode": "new"},
            )
        data = form.cleaned_data
        name_ru, name_cn = ROLE_DEFAULTS.get(data["role_code"], (data["role_code"], data["role_code"]))
        role, _ = Role.objects.get_or_create(
            code=data["role_code"],
            defaults={"name_ru": name_ru, "name_cn": name_cn},
        )
        company = Company.objects.create(
            name_ru=data["company_name_ru"],
            name_cn=data["company_name_cn"],
            inn=data["inn"],
            country=data["country"],
        )
        user = User.objects.create_user(
            username=data["username"],
            email=data["email"],
            password=data["password"],
            full_name=data["full_name"],
            role=role,
            company=company,
        )
        UserOrganization.objects.get_or_create(
            user=user, company=company, defaults={"role": role, "is_primary": True}
        )
        Consent.objects.create(user=user, purpose="pdn_processing_152fz", doc_version="2026.1")
        Consent.objects.create(user=user, purpose="crossborder_deal_exchange", doc_version="2026.1")
        AuditLog.objects.create(
            actor=user,
            action="company_registered",
            target_model="Company",
            target_id=company.pk,
            details={"company_ru": company.name_ru, "inn": company.inn or ""},
            ip_address=request.META.get("REMOTE_ADDR") or None,
        )
        admins = User.objects.filter(
            Q(role__code=Role.Code.ADMIN) | Q(is_superuser=True),
            is_active=True,
            company__country=company.country,
        ).distinct()
        for admin_user in admins:
            Notification.objects.create(
                user=admin_user,
                ntype="company_review",
                title=f"Новая компания на верификацию: {company.name_ru} / 新企业待资质审核：{company.name_cn or company.name_ru}",
                body=f"ИНН: {company.inn or '—'}, логин: {user.username} / 税号：{company.inn or '—'}，注册账号：{user.username}",
            )
        login(request, user)
        refresh = RefreshToken.for_user(user)
        request.session["jwt_access"] = str(refresh.access_token)
        request.session["jwt_refresh"] = str(refresh)
        messages.success(
            request,
            "Регистрация компании выполнена. Заявка отправлена администратору на верификацию. / 企业注册成功，已提交平台管理员进行资质审核。",
        )
        return redirect("core:dashboard")


class ProfileView(LoginRequiredMixin, View):
    """P-04: User profile, organization info, password change, 152-FZ consents, and mobile devices."""
    template_name = "accounts/profile.html"

    def _context(self, request, form=None, password_form=None, company_form=None, active_tab=None):
        tab = active_tab or request.GET.get("tab", "profile")
        if tab not in ("profile", "security", "privacy"):
            tab = "profile"
        comp = request.user.company
        if company_form is None and comp and not comp.verified_at:
            company_form = CompanyProfileForm(instance=comp)
        invite_code = (
            generate_company_invite_code(comp)
            if (comp and comp.verified_at and comp.inn not in ("0000000001", "0000000002"))
            else ""
        )
        return {
            "form": form or ProfileForm(instance=request.user),
            "password_form": password_form or TradeLitePasswordChangeForm(user=request.user),
            "company_form": company_form,
            "company_invite_code": invite_code,
            "consents": request.user.consents.all().order_by("-granted_at"),
            "devices": request.user.devices.all().order_by("-last_seen_at"),
            "active_tab": tab,
        }

    def get(self, request):
        return render(request, self.template_name, self._context(request))

    def post(self, request):
        blocked = check_consent_blocked(request, purposes=("pdn_processing_152fz",))
        if blocked:
            return blocked
        form = ProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            user = form.save()
            messages.success(request, "Профиль обновлён. / 个人资料已更新。")
            response = redirect("accounts:profile")
            return _apply_user_language(request, response, user.locale)
        return render(request, self.template_name, self._context(request, form=form))


class ChangePasswordView(LoginRequiredMixin, View):
    """P-04 sub-action: change password while preserving the active login session."""

    def post(self, request):
        pwd_form = TradeLitePasswordChangeForm(user=request.user, data=request.POST)
        if pwd_form.is_valid():
            user = pwd_form.save()
            update_session_auth_hash(request, user)
            messages.success(request, "Пароль успешно изменён. / 密码已更新。")
            return redirect(f"{reverse('accounts:profile')}?tab=security")
        return render(
            request,
            "accounts/profile.html",
            {
                "form": ProfileForm(instance=request.user),
                "password_form": pwd_form,
                "consents": request.user.consents.all().order_by("-granted_at"),
                "devices": request.user.devices.all().order_by("-last_seen_at"),
                "active_tab": "security",
            },
        )


CONSENT_LABELS = {
    "pdn_processing_152fz": ("Обработка ПДн (152-ФЗ)", "个人信息处理授权"),
    "crossborder_deal_exchange": ("Трансграничный обмен данными", "跨境交易数据共享授权"),
}


class ToggleConsentView(LoginRequiredMixin, View):
    """P-04 sub-action: revoke or restore a user's own 152-FZ consent."""

    def post(self, request, pk):
        consent = get_object_or_404(Consent, pk=pk, user=request.user)
        label_ru, label_cn = CONSENT_LABELS.get(consent.purpose, (consent.purpose, consent.purpose))
        if consent.revoked_at is None:
            consent.revoked_at = timezone.now()
            messages.warning(request, f"Согласие «{label_ru}» отозвано. / 已撤回「{label_cn}」。")
        else:
            consent.revoked_at = None
            messages.success(request, f"Согласие «{label_ru}» восстановлено. / 已恢复「{label_cn}」。")
        consent.save(update_fields=["revoked_at"])
        AuditLog.objects.create(
            actor=request.user,
            action="toggle_consent",
            target_model="User",
            target_id=request.user.pk,
            details={"username": request.user.username, "code": consent.purpose, "is_active": consent.revoked_at is None},
            ip_address=request.META.get("REMOTE_ADDR") or None,
        )
        return redirect(f"{reverse('accounts:profile')}?tab=privacy")

class UnbindDeviceView(LoginRequiredMixin, View):
    """P-04 sub-action: unbind a registered React Native / Android device."""

    def post(self, request, pk):
        device = get_object_or_404(Device, pk=pk, user=request.user)
        label = f"{device.platform} {device.app_version}".strip()
        device.delete()
        messages.info(request, f"Устройство ({label}) отвязано. / 已解绑移动设备（{label}）。")
        return redirect("accounts:profile")


class UpdateCompanyProfileView(LoginRequiredMixin, View):
    """P-04 sub-action: allow enterprise user to fix & resubmit company details while unverified/rejected."""

    def post(self, request):
        comp = request.user.company
        if not comp:
            messages.error(request, "Компания не привязана к профилю. / 当前账号未绑定企业。")
            return redirect("accounts:profile")
        if comp.verified_at:
            messages.warning(
                request,
                "Верифицированные реквизиты компании заблокированы от редактирования. / 企业已通过认证，法定资料已锁定不可自行修改。",
            )
            return redirect("accounts:profile")

        form = CompanyProfileForm(request.POST, instance=comp)
        if not form.is_valid():
            return render(
                request,
                "accounts/profile.html",
                ProfileView()._context(request, company_form=form, active_tab="profile"),
            )
        comp = form.save(commit=False)
        comp.rejected_at = None
        comp.rejection_reason = ""
        comp.save()

        AuditLog.objects.create(
            actor=request.user,
            action="company_resubmitted",
            target_model="Company",
            target_id=comp.pk,
            details={"company_ru": comp.name_ru, "inn": comp.inn or ""},
            ip_address=request.META.get("REMOTE_ADDR") or None,
        )
        admins = User.objects.filter(
            Q(role__code=Role.Code.ADMIN) | Q(is_superuser=True),
            is_active=True,
            company__country=comp.country,
        ).distinct()
        for admin_user in admins:
            Notification.objects.create(
                user=admin_user,
                ntype="company_review",
                title=f"Повторная заявка компании: {comp.name_ru} / 企业已修正资料并重新提交审核：{comp.name_cn or comp.name_ru}",
                body=f"ИНН: {comp.inn or '—'}, отправитель: {request.user.username} / 税号：{comp.inn or '—'}，提交人：{request.user.username}",
            )
        messages.success(
            request,
            "Реквизиты компании обновлены и повторно отправлены на проверку администратору. / 企业资料已更新并重新提交平台管理员审核。",
        )
        return redirect("accounts:profile")


class SwitchOrganizationView(LoginRequiredMixin, View):
    """Switch active enterprise organization and immediately sync role permissions, data scope, and JWT."""

    def post(self, request):
        raw_id = request.POST.get("company_id")
        try:
            company_id = int(raw_id)
        except (TypeError, ValueError):
            messages.error(request, "Некорректная организация. / 无效的企业组织。")
            return redirect("core:dashboard")

        membership, err, _ = switch_user_organization(request.user, company_id, ip=get_client_ip(request))
        if err:
            messages.error(request, err)
            return redirect("core:dashboard")

        refresh = RefreshToken.for_user(request.user)
        request.session["jwt_access"] = str(refresh.access_token)
        request.session["jwt_refresh"] = str(refresh)
        messages.success(
            request,
            f"Организация переключена: {membership.company.name_ru} ({membership.role.name_ru}). / "
            f"已切换企业组织：{membership.company.name_cn or membership.company.name_ru}（{membership.role.name_cn}），数据与操作权限已同步更新。",
        )
        return redirect("core:dashboard")
