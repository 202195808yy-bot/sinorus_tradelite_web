from django import forms
from .models import Offer, Request


class RFQCreateForm(forms.ModelForm):
    class Meta:
        model = Request
        fields = ["title", "category_code", "qty", "qty_min", "qty_max", "unit", "target_price", "currency", "incoterms", "deadline"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "category_code": forms.TextInput(attrs={"class": "form-control", "placeholder": "CAT-01"}),
            "qty": forms.NumberInput(attrs={"class": "form-control", "step": "0.001"}),
            "qty_min": forms.NumberInput(attrs={"class": "form-control", "step": "0.001"}),
            "qty_max": forms.NumberInput(attrs={"class": "form-control", "step": "0.001"}),
            "unit": forms.TextInput(attrs={"class": "form-control"}),
            "target_price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            "currency": forms.Select(choices=[("CNY", "CNY"), ("RUB", "RUB"), ("USD", "USD")], attrs={"class": "form-select"}),
            "incoterms": forms.TextInput(attrs={"class": "form-control"}),
            "deadline": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
        }


class OfferSubmitForm(forms.ModelForm):
    class Meta:
        model = Offer
        fields = ["price", "currency", "moq", "lead_days", "incoterms", "valid_until"]
        widgets = {
            "price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            "currency": forms.Select(choices=[("CNY", "CNY"), ("RUB", "RUB"), ("USD", "USD")], attrs={"class": "form-select"}),
            "moq": forms.NumberInput(attrs={"class": "form-control", "step": "0.001"}),
            "lead_days": forms.NumberInput(attrs={"class": "form-control"}),
            "incoterms": forms.TextInput(attrs={"class": "form-control"}),
            "valid_until": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
        }
