from django import forms
from .models import Payment


class PaymentConfirmForm(forms.ModelForm):
    class Meta:
        model = Payment
        fields = ["order", "number", "amount", "currency", "method", "bank_ref"]
        widgets = {
            "order": forms.Select(attrs={"class": "form-select"}),
            "number": forms.TextInput(attrs={"class": "form-control"}),
            "amount": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            "currency": forms.Select(choices=[("CNY", "CNY"), ("RUB", "RUB"), ("USD", "USD")], attrs={"class": "form-select"}),
            "method": forms.TextInput(attrs={"class": "form-control"}),
            "bank_ref": forms.TextInput(attrs={"class": "form-control"}),
        }
