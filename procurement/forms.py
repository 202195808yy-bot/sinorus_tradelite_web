from django import forms
from .models import Offer, Request


class RFQCreateForm(forms.ModelForm):
    class Meta:
        model = Request
        fields = ["title", "category_code", "qty", "qty_min", "qty_max", "unit", "target_price", "currency", "incoterms", "deadline"]
        labels = {
            "title": "Наименование товара / 采购品名",
            "category_code": "Код категории / 分类编码",
            "qty": "Плановое количество / 采购数量",
            "qty_min": "Мин. объём / 最小数量（可选）",
            "qty_max": "Макс. объём / 最大数量（可选）",
            "unit": "Единица изм. / 计量单位",
            "target_price": "Целевая цена / 目标总价（可选）",
            "currency": "Валюта / 币种",
            "incoterms": "Базис поставки (Incoterms) / 贸易术语",
            "deadline": "Срок приёма предложений / 报价截止日期",
        }
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "category_code": forms.TextInput(attrs={"class": "form-control", "placeholder": "CAT-01"}),
            "qty": forms.NumberInput(attrs={"class": "form-control", "step": "0.001", "min": "0.001"}),
            "qty_min": forms.NumberInput(attrs={"class": "form-control", "step": "0.001", "min": "0.001"}),
            "qty_max": forms.NumberInput(attrs={"class": "form-control", "step": "0.001", "min": "0.001"}),
            "unit": forms.TextInput(attrs={"class": "form-control"}),
            "target_price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01"}),
            "currency": forms.Select(choices=[("CNY", "CNY"), ("RUB", "RUB"), ("USD", "USD")], attrs={"class": "form-select"}),
            "incoterms": forms.TextInput(attrs={"class": "form-control", "placeholder": "FOB / CIF / DAP"}),
            "deadline": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
        }

    def clean_qty(self):
        qty = self.cleaned_data.get("qty")
        if qty is not None and qty <= 0:
            raise forms.ValidationError("Количество должно быть больше 0 / 采购数量必须大于 0。")
        return qty

    def clean_target_price(self):
        price = self.cleaned_data.get("target_price")
        if price is not None and price <= 0:
            raise forms.ValidationError("Целевая цена должна быть больше 0 / 目标价格必须大于 0。")
        return price

    def clean(self):
        cleaned = super().clean()
        qmin = cleaned.get("qty_min")
        qmax = cleaned.get("qty_max")
        if qmin is not None and qmin <= 0:
            self.add_error("qty_min", "Мин. объём должен быть больше 0 / 最小数量必须大于 0。")
        if qmax is not None and qmax <= 0:
            self.add_error("qty_max", "Макс. объём должен быть больше 0 / 最大数量必须大于 0。")
        if qmin is not None and qmax is not None and qmin > qmax:
            self.add_error("qty_max", "Макс. объём не может быть меньше минимального / 最大数量不能小于最小数量。")
        return cleaned


class OfferSubmitForm(forms.ModelForm):
    class Meta:
        model = Offer
        fields = ["price", "currency", "moq", "lead_days", "incoterms", "valid_until"]
        labels = {
            "price": "Цена предложения / 报价金额",
            "currency": "Валюта / 币种",
            "moq": "MOQ / 最小起订量",
            "lead_days": "Срок поставки (дн.) / 交货周期（天）",
            "incoterms": "Incoterms / 贸易术语",
            "valid_until": "Действительно до / 报价有效期至",
        }
        widgets = {
            "price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01"}),
            "currency": forms.Select(choices=[("CNY", "CNY"), ("RUB", "RUB"), ("USD", "USD")], attrs={"class": "form-select"}),
            "moq": forms.NumberInput(attrs={"class": "form-control", "step": "0.001", "min": "0.001"}),
            "lead_days": forms.NumberInput(attrs={"class": "form-control", "min": "1"}),
            "incoterms": forms.TextInput(attrs={"class": "form-control", "placeholder": "FOB / CIF / DAP"}),
            "valid_until": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
        }

    def clean_price(self):
        price = self.cleaned_data.get("price")
        if price is not None and price <= 0:
            raise forms.ValidationError("Цена должна быть больше 0 / 报价金额必须大于 0。")
        return price

    def clean_moq(self):
        moq = self.cleaned_data.get("moq")
        if moq is not None and moq <= 0:
            raise forms.ValidationError("MOQ должен быть больше 0 / 最小起订量必须大于 0。")
        return moq

    def clean_lead_days(self):
        lead_days = self.cleaned_data.get("lead_days")
        if lead_days is not None and lead_days <= 0:
            raise forms.ValidationError("Срок поставки должен быть не менее 1 дня / 交货周期至少为 1 天。")
        return lead_days
