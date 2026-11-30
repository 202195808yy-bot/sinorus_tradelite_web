from django import forms
from django.contrib.auth.forms import AuthenticationForm

from .models import Company, Role, User


class LoginForm(AuthenticationForm):
    username = forms.CharField(widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Логин / Email"}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": "Пароль"}))


class CompanyRegisterForm(forms.Form):
    username = forms.CharField(max_length=64, widget=forms.TextInput(attrs={"class": "form-control"}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={"class": "form-control"}))
    full_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"class": "form-control"}))
    password = forms.CharField(min_length=8, widget=forms.PasswordInput(attrs={"class": "form-control"}))
    role_code = forms.ChoiceField(
        choices=[
            (Role.Code.BUYER, "Покупатель / 采购商"),
            (Role.Code.SUPPLIER, "Поставщик / 供应商"),
            (Role.Code.LOGISTICS, "Логистический оператор / 物流服务商"),
            (Role.Code.CUSTOMS, "Таможенный представитель / 报关代理"),
            (Role.Code.FINANCE, "Финансовый специалист / 财务专员"),
        ],
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    company_name_ru = forms.CharField(max_length=200, widget=forms.TextInput(attrs={"class": "form-control"}))
    company_name_cn = forms.CharField(max_length=200, widget=forms.TextInput(attrs={"class": "form-control"}))
    inn = forms.CharField(max_length=12, required=False, widget=forms.TextInput(attrs={"class": "form-control"}))
    country = forms.ChoiceField(choices=Company.Country.choices, widget=forms.Select(attrs={"class": "form-select"}))
    consent_pdn = forms.BooleanField(required=True, label="Согласие на обработку ПДн (152-ФЗ ст. 9)")
    consent_crossborder = forms.BooleanField(required=True, label="Согласие на обмен реквизитами сделки РФ↔КНР")


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["full_name", "email", "phone", "locale"]
        widgets = {
            "full_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control"}),
            "locale": forms.Select(attrs={"class": "form-select"}),
        }
