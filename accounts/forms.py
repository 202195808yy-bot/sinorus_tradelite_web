from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.contrib.auth.password_validation import validate_password

from .auth_security import (
    MAX_LOGIN_ATTEMPTS,
    check_lockout,
    clear_login_failures,
    get_client_ip,
    lockout_message,
    record_login_failure,
    resolve_company_by_invite_code,
    resolve_user,
)
from .models import Company, Role, User


class LoginForm(AuthenticationForm):
    username = forms.CharField(
        label="Логин или рабочий email / 用户名或工作邮箱",
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "buyer_ivan или buyer@sinorus.ru",
                "autofocus": True,
            }
        ),
    )
    password = forms.CharField(
        label="Пароль / 密码",
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": "Пароль / 密码"}),
    )

    def clean(self):
        identifier = (self.cleaned_data.get("username") or "").strip()
        password = self.cleaned_data.get("password")
        ip = get_client_ip(self.request)

        if identifier and password:
            locked, retry_after, _ = check_lockout(identifier, ip)
            if locked:
                raise forms.ValidationError(lockout_message(retry_after), code="locked")

            matched = resolve_user(identifier)
            actual_username = matched.username if matched else identifier
            self.user_cache = authenticate(self.request, username=actual_username, password=password)
            if self.user_cache is None:
                now_locked, remaining, retry = record_login_failure(identifier, ip, request=self.request)
                if now_locked:
                    raise forms.ValidationError(lockout_message(retry), code="locked")
                raise forms.ValidationError(
                    f"Неверный логин/email или пароль (осталось попыток: {remaining} из {MAX_LOGIN_ATTEMPTS}). / "
                    f"账号/邮箱或密码错误（剩余尝试次数：{remaining}/{MAX_LOGIN_ATTEMPTS}）。",
                    code="invalid_login",
                )
            self.confirm_login_allowed(self.user_cache)
            clear_login_failures(identifier, ip)
            clear_login_failures(self.user_cache.username, ip)
            if self.user_cache.email:
                clear_login_failures(self.user_cache.email, ip)
        return self.cleaned_data


class CompanyRegisterForm(forms.Form):
    username = forms.CharField(
        max_length=64,
        label="Логин / 用户名",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    email = forms.EmailField(
        label="Email / 电子邮箱",
        widget=forms.EmailInput(attrs={"class": "form-control"}),
    )
    full_name = forms.CharField(
        max_length=150,
        label="ФИО / 姓名",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    password = forms.CharField(
        min_length=8,
        label="Пароль (мин. 8 симв.) / 密码（至少 8 位）",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )
    password_confirm = forms.CharField(
        min_length=8,
        label="Подтверждение пароля / 确认密码",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )
    role_code = forms.ChoiceField(
        label="Роль участника / 参与方角色",
        choices=[
            (Role.Code.BUYER, "R1 Покупатель / 采购商"),
            (Role.Code.SUPPLIER, "R2 Поставщик / 供应商"),
            (Role.Code.LOGISTICS, "R3 Логистический оператор / 物流服务商"),
            (Role.Code.CUSTOMS, "R4 Таможенный представитель / 报关代理"),
            (Role.Code.FINANCE, "R5 Финансовый специалист / 财务专员"),
        ],
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    company_name_ru = forms.CharField(
        max_length=200,
        label="Название компании (RU) / 企业俄文名称",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    company_name_cn = forms.CharField(
        max_length=200,
        label="Название компании (CN) / 企业中文名称",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    inn = forms.CharField(
        max_length=12,
        required=False,
        label="ИНН / 税号（可选，10–12 位数字）",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "7701234567"}),
    )
    country = forms.ChoiceField(
        label="Страна регистрации / 注册国家",
        choices=Company.Country.choices,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    consent_pdn = forms.BooleanField(
        required=True,
        label="Согласие на обработку ПДн (152-ФЗ ст. 9) / 同意个人数据处理授权",
    )
    consent_crossborder = forms.BooleanField(
        required=True,
        label="Согласие на обмен реквизитами сделки РФ↔КНР / 同意中俄跨境交易数据交换",
    )

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Пользователь с таким логином уже существует / 该用户名已被注册。")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Этот Email уже зарегистрирован / 该电子邮箱已被注册。")
        return email

    def clean_inn(self):
        inn = (self.cleaned_data.get("inn") or "").strip()
        if inn:
            if not inn.isdigit() or not (10 <= len(inn) <= 12):
                raise forms.ValidationError("ИНН должен содержать 10–12 цифр / 税号应为 10–12 位数字。")
            if Company.objects.filter(inn=inn).exists():
                raise forms.ValidationError("Компания с таким ИНН уже зарегистрирована / 该税号（ИНН）已被注册。")
        return inn or None

    def clean_password(self):
        pwd = self.cleaned_data.get("password")
        if pwd:
            validate_password(pwd)
        return pwd

    def clean(self):
        cleaned = super().clean()
        pwd = cleaned.get("password")
        pwd2 = cleaned.get("password_confirm")
        if pwd and pwd2 and pwd != pwd2:
            self.add_error("password_confirm", "Пароли не совпадают / 两次输入的密码不一致。")
        return cleaned


class JoinCompanyRegisterForm(forms.Form):
    """Register a new employee (R1-R5) and bind them to an existing company via its HMAC invite code."""
    invite_code = forms.CharField(
        max_length=24,
        label="Код приглашения компании / 企业邀请码",
        widget=forms.TextInput(attrs={"class": "form-control text-uppercase", "placeholder": "SR-1-XXXXXX"}),
    )
    username = forms.CharField(
        max_length=64,
        label="Логин / 用户名",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    email = forms.EmailField(
        label="Email / 电子邮箱",
        widget=forms.EmailInput(attrs={"class": "form-control"}),
    )
    full_name = forms.CharField(
        max_length=150,
        label="ФИО / 姓名",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    role_code = forms.ChoiceField(
        label="Роль участника / 岗位角色",
        choices=[
            (Role.Code.BUYER, "R1 Покупатель / 采购商"),
            (Role.Code.SUPPLIER, "R2 Поставщик / 供应商"),
            (Role.Code.LOGISTICS, "R3 Логистический оператор / 物流服务商"),
            (Role.Code.CUSTOMS, "R4 Таможенный представитель / 报关代理"),
            (Role.Code.FINANCE, "R5 Финансовый специалист / 财务专员"),
        ],
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    password = forms.CharField(
        min_length=8,
        label="Пароль (мин. 8 симв.) / 密码（至少 8 位）",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )
    password_confirm = forms.CharField(
        min_length=8,
        label="Подтверждение пароля / 确认密码",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )
    consent_pdn = forms.BooleanField(
        required=True,
        label="Согласие на обработку ПДн (152-ФЗ ст. 9) / 同意个人数据处理授权",
    )
    consent_crossborder = forms.BooleanField(
        required=True,
        label="Согласие на обмен реквизитами сделки РФ↔КНР / 同意中俄跨境交易数据交换",
    )

    def clean_invite_code(self):
        code = (self.cleaned_data.get("invite_code") or "").strip().upper()
        comp = resolve_company_by_invite_code(code)
        if not comp:
            raise forms.ValidationError("Недействительный код приглашения компании / 企业邀请码无效，请向同事核对。")
        if comp.rejected_at:
            raise forms.ValidationError("Заявка этой компании отклонена. Сначала исправьте реквизиты. / 该企业资质已被驳回，请待企业修正并通过审核后再加入。")
        if not comp.verified_at:
            raise forms.ValidationError("Компания ещё не прошла верификацию платформы. / 该企业尚未通过平台资质认证，认证通过后方可邀请同事加入。")
        self.matched_company = comp
        return code

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Пользователь с таким логином уже существует / 该用户名已被注册。")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Этот Email уже зарегистрирован / 该电子邮箱已被注册。")
        return email

    def clean_password(self):
        pwd = self.cleaned_data.get("password")
        if pwd:
            validate_password(pwd)
        return pwd

    def clean(self):
        cleaned = super().clean()
        pwd = cleaned.get("password")
        pwd2 = cleaned.get("password_confirm")
        if pwd and pwd2 and pwd != pwd2:
            self.add_error("password_confirm", "Пароли не совпадают / 两次输入的密码不一致。")
        return cleaned


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["full_name", "email", "phone", "locale"]
        labels = {
            "full_name": "ФИО / 姓名",
            "email": "Эл. почта / 电子邮箱",
            "phone": "Телефон / 联系电话",
            "locale": "Язык интерфейса / 界面语言",
        }
        widgets = {
            "full_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control"}),
            "locale": forms.Select(
                choices=[(User.Locale.RU, "Русский"), (User.Locale.ZH, "中文"), (User.Locale.EN, "English")],
                attrs={"class": "form-select"},
            ),
        }


class CompanyProfileForm(forms.ModelForm):
    """Self-service company statutory profile edit while pending or rejected (locked once verified)."""

    class Meta:
        model = Company
        fields = ["name_ru", "name_cn", "inn", "country", "address"]
        labels = {
            "name_ru": "Название компании (RU) / 企业俄文全称",
            "name_cn": "Название компании (CN) / 企业中文全称",
            "inn": "ИНН / 税号（10–12 位数字）",
            "country": "Страна регистрации / 注册国家",
            "address": "Юридический адрес / 注册地址",
        }
        widgets = {
            "name_ru": forms.TextInput(attrs={"class": "form-control"}),
            "name_cn": forms.TextInput(attrs={"class": "form-control"}),
            "inn": forms.TextInput(attrs={"class": "form-control", "placeholder": "7701234567"}),
            "country": forms.Select(attrs={"class": "form-select"}),
            "address": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def clean_inn(self):
        inn = (self.cleaned_data.get("inn") or "").strip()
        if inn:
            if not inn.isdigit() or not (10 <= len(inn) <= 12):
                raise forms.ValidationError("ИНН должен содержать 10–12 цифр / 税号应为 10–12 位数字。")
            qs = Company.objects.filter(inn=inn)
            if self.instance and self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise forms.ValidationError("Этот ИНН уже зарегистрирован другой компанией / 该税号已被其他企业占用。")
        return inn or None


class TradeLitePasswordChangeForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["old_password"].label = "Текущий пароль / 当前密码"
        self.fields["new_password1"].label = "Новый пароль / 新密码"
        self.fields["new_password2"].label = "Повторите новый пароль / 确认新密码"
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"
