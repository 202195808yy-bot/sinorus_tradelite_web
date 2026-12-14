from django import forms
from catalog.models import Category
from .models import Offer, Request

INCOTERMS_CHOICES = [
    ("FOB", "FOB (Франко борт) / FOB（离岸价）"),
    ("CIF", "CIF (Стоимость, страхование и фрахт) / CIF（到岸价）"),
    ("EXW", "EXW (Франко завод) / EXW（工厂交货）"),
    ("FCA", "FCA (Франко перевозчик) / FCA（货交承运人）"),
    ("CFR", "CFR (Стоимость и фрахт) / CFR（成本加运费）"),
    ("CPT", "CPT (Фрахт оплачен до) / CPT（运费付至）"),
    ("CIP", "CIP (Фрахт и страхование оплачены до) / CIP（运费保险费付至）"),
    ("DAP", "DAP (Поставка в месте назначения) / DAP（目的地交货）"),
    ("DPU", "DPU (Поставка на месте выгрузки) / DPU（卸货地交货）"),
    ("DDP", "DDP (Поставка с оплатой пошлин) / DDP（完税后交货）"),
]

UNIT_WIDGET_ATTRS = {
    "class": "form-control",
    "list": "unitSuggestions",
    "autocomplete": "off",
    "placeholder": "Выберите или введите (шт., кг, м...) / 点击选择常用单位，或直接输入其他单位...",
}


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
            "category_code": forms.Select(attrs={"class": "form-select"}),
            "qty": forms.NumberInput(attrs={"class": "form-control", "step": "0.001", "min": "0.001"}),
            "qty_min": forms.NumberInput(attrs={"class": "form-control", "step": "0.001", "min": "0.001"}),
            "qty_max": forms.NumberInput(attrs={"class": "form-control", "step": "0.001", "min": "0.001"}),
            "unit": forms.TextInput(attrs=UNIT_WIDGET_ATTRS),
            "target_price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01"}),
            "currency": forms.Select(choices=[("CNY", "CNY"), ("RUB", "RUB"), ("USD", "USD")], attrs={"class": "form-select"}),
            "incoterms": forms.Select(choices=INCOTERMS_CHOICES, attrs={"class": "form-select"}),
            "deadline": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk and not self.initial.get("unit"):
            self.initial["unit"] = ""
        cat_choices = [("", "Выберите категорию / 请选择商品分类")] + [
            (c.code, f"{c.code} — {c.name_ru} / {c.name_cn}")
            for c in Category.objects.all().order_by("code")
        ]
        current_code = self.initial.get("category_code") or (self.instance.category_code if self.instance.pk else "")
        if current_code and all(code != current_code for code, _ in cat_choices):
            cat_choices.append((current_code, current_code))
        self.fields["category_code"].widget.choices = cat_choices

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
            "moq": "Мин. партия (MOQ) / 最小起订量",
            "lead_days": "Срок поставки (дн.) / 交货周期（天）",
            "incoterms": "Базис поставки (Incoterms) / 贸易术语",
            "valid_until": "Действительно до / 报价有效期至",
        }
        widgets = {
            "price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01"}),
            "currency": forms.Select(choices=[("CNY", "CNY"), ("RUB", "RUB"), ("USD", "USD")], attrs={"class": "form-select"}),
            "moq": forms.NumberInput(attrs={"class": "form-control", "step": "0.001", "min": "0.001"}),
            "lead_days": forms.NumberInput(attrs={"class": "form-control", "min": "1"}),
            "incoterms": forms.Select(choices=INCOTERMS_CHOICES, attrs={"class": "form-select"}),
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
