from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView, LogoutView
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone, translation
from django.views import View

from core.views import LOCALE_TO_DJANGO_LANG
from .forms import CompanyRegisterForm, LoginForm, ProfileForm, TradeLitePasswordChangeForm
from .models import Company, Consent, Device, Role, User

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
    """P-02: User login page with automatic locale synchronization."""
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        return _apply_user_language(self.request, response, self.request.user.locale)


class UserLogoutView(LogoutView):
    """POST-only logout with confirmation message."""

    def dispatch(self, request, *args, **kwargs):
        if request.method == "POST" and request.user.is_authenticated:
            messages.info(request, "Вы вышли из системы. / 您已安全退出。")
        return super().dispatch(request, *args, **kwargs)


class CompanyRegisterView(View):
    """P-03: Company registration + 152-FZ granular consents."""
    template_name = "accounts/register.html"

    def get(self, request):
        if request.user.is_authenticated:
            return redirect("core:dashboard")
        return render(request, self.template_name, {"form": CompanyRegisterForm()})

    @transaction.atomic
    def post(self, request):
        if request.user.is_authenticated:
            return redirect("core:dashboard")
        form = CompanyRegisterForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form})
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
        Consent.objects.create(user=user, purpose="pdn_processing_152fz", doc_version="2026.1")
        Consent.objects.create(user=user, purpose="crossborder_deal_exchange", doc_version="2026.1")
        login(request, user)
        messages.success(request, "Регистрация компании выполнена успешно. / 企业注册成功。")
        return redirect("core:dashboard")


class ProfileView(LoginRequiredMixin, View):
    """P-04: User profile, organization info, password change, 152-FZ consents, and mobile devices."""
    template_name = "accounts/profile.html"

    def _context(self, request, form=None, password_form=None):
        return {
            "form": form or ProfileForm(instance=request.user),
            "password_form": password_form or TradeLitePasswordChangeForm(user=request.user),
            "consents": request.user.consents.all().order_by("-granted_at"),
            "devices": request.user.devices.all().order_by("-last_seen_at"),
        }

    def get(self, request):
        return render(request, self.template_name, self._context(request))

    def post(self, request):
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
            return redirect("accounts:profile")
        return render(
            request,
            "accounts/profile.html",
            {
                "form": ProfileForm(instance=request.user),
                "password_form": pwd_form,
                "consents": request.user.consents.all().order_by("-granted_at"),
                "devices": request.user.devices.all().order_by("-last_seen_at"),
            },
        )


class ToggleConsentView(LoginRequiredMixin, View):
    """P-04 sub-action: revoke or restore a user's own 152-FZ consent."""

    def post(self, request, pk):
        consent = get_object_or_404(Consent, pk=pk, user=request.user)
        if consent.revoked_at is None:
            consent.revoked_at = timezone.now()
            messages.warning(request, f"Согласие «{consent.purpose}» отозвано. / 已撤回授权「{consent.purpose}」。")
        else:
            consent.revoked_at = None
            messages.success(request, f"Согласие «{consent.purpose}» восстановлено. / 已恢复授权「{consent.purpose}」。")
        consent.save(update_fields=["revoked_at"])
        return redirect("accounts:profile")


class UnbindDeviceView(LoginRequiredMixin, View):
    """P-04 sub-action: unbind a registered React Native / Android device."""

    def post(self, request, pk):
        device = get_object_or_404(Device, pk=pk, user=request.user)
        label = f"{device.platform} {device.app_version}".strip()
        device.delete()
        messages.info(request, f"Устройство ({label}) отвязано. / 已解绑移动设备（{label}）。")
        return redirect("accounts:profile")
