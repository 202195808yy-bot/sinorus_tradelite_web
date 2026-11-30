from django import forms
from .models import Product


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ["category", "title_ru", "title_cn", "hs_code", "unit", "moq", "photo_url"]
        widgets = {
            "category": forms.Select(attrs={"class": "form-select"}),
            "title_ru": forms.TextInput(attrs={"class": "form-control"}),
            "title_cn": forms.TextInput(attrs={"class": "form-control"}),
            "hs_code": forms.TextInput(attrs={"class": "form-control"}),
            "unit": forms.TextInput(attrs={"class": "form-control"}),
            "moq": forms.NumberInput(attrs={"class": "form-control", "step": "0.001"}),
            "photo_url": forms.URLInput(attrs={"class": "form-control"}),
        }
