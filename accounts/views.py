from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView, LogoutView
from django.db import transaction
from django.shortcuts import redirect, render
from django.views import View

from .forms import CompanyRegisterForm, LoginForm, ProfileForm
from .models import Company, Consent, Role, User


class UserLoginView(LoginView):
    """P-02: User login page."""
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


class UserLogoutView(LogoutView):
    pass


class CompanyRegisterView(View):
    """P-03: Company registration + 152-FZ granular consents."""
    template_name = "accounts/register.html"

    def get(self, request):
        return render(request, self.template_name, {"form": CompanyRegisterForm()})

    @transaction.atomic
    def post(self, request):
        form = CompanyRegisterForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form})
        data = form.cleaned_data
        role, _ = Role.objects.get_or_create(
            code=data["role_code"],
            defaults={"name_ru": data["role_code"], "name_cn": data["role_code"]},
        )
        company = Company.objects.create(
            name_ru=data["company_name_ru"],
            name_cn=data["company_name_cn"],
            inn=data["inn"] or None,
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
        messages.success(request, "Регистрация компании выполнена успешно.")
        return redirect("core:dashboard")


class ProfileView(LoginRequiredMixin, View):
    """P-04: User profile, organization info, and 152-FZ consents."""
    template_name = "accounts/profile.html"

    def get(self, request):
        form = ProfileForm(instance=request.user)
        consents = request.user.consents.all().order_by("-granted_at")
        return render(request, self.template_name, {"form": form, "consents": consents})

    def post(self, request):
        form = ProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Профиль обновлён.")
            return redirect("accounts:profile")
        consents = request.user.consents.all().order_by("-granted_at")
        return render(request, self.template_name, {"form": form, "consents": consents})
