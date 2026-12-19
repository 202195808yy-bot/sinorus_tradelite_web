import os
from django import forms
from procurement.forms import UNIT_WIDGET_ATTRS
from .models import Product

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB


class ProductForm(forms.ModelForm):
    photo_file = forms.FileField(
        required=False,
        label="Фото товара (загрузка файла) / 上传商品图片",
        widget=forms.FileInput(
            attrs={
                "class": "d-none",
                "accept": "image/png,image/jpeg,image/webp,image/gif",
                "id": "id_photo_file",
            }
        ),
    )
    photo_url = forms.CharField(
        required=False,
        max_length=500,
        label="Или ссылка на фото (необязательно) / 或填写图片链接（可选）",
        widget=forms.TextInput(attrs={"class": "form-control form-control-sm", "placeholder": "/static/img/catalog/... 或 https://..."}),
    )

    class Meta:
        model = Product
        fields = [
            "category",
            "title_ru",
            "title_cn",
            "hs_code",
            "unit",
            "moq",
            "ref_price",
            "ref_currency",
            "lead_days",
            "quality_grade",
            "specs_ru",
            "specs_cn",
            "photo_url",
        ]
        labels = {
            "category": "Категория / 商品分类",
            "title_ru": "Наименование (RU) / 俄文品名",
            "title_cn": "Наименование (CN) / 中文品名",
            "hs_code": "Код ТН ВЭД / HS 编码",
            "unit": "Единица изм. / 计量单位",
            "moq": "Минимальный заказ (MOQ) / 最小起订量",
            "ref_price": "Ориентировочная цена за ед. / 参考单价（可选）",
            "ref_currency": "Валюта цены / 参考币种",
            "lead_days": "Срок производства (дн.) / 常规交期（天）",
            "quality_grade": "Класс качества / 质量等级与认证",
            "specs_ru": "Характеристики (RU) / 俄文规格参数",
            "specs_cn": "Характеристики (CN) / 中文规格参数",
        }
        widgets = {
            "category": forms.Select(attrs={"class": "form-select"}),
            "title_ru": forms.TextInput(attrs={"class": "form-control"}),
            "title_cn": forms.TextInput(attrs={"class": "form-control"}),
            "hs_code": forms.TextInput(attrs={"class": "form-control", "placeholder": "5201009000"}),
            "unit": forms.TextInput(attrs=UNIT_WIDGET_ATTRS),
            "moq": forms.NumberInput(attrs={"class": "form-control", "step": "0.001", "min": "0.001"}),
            "ref_price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01", "placeholder": "28.00"}),
            "ref_currency": forms.Select(choices=[("CNY", "CNY (¥)"), ("RUB", "RUB (₽)"), ("USD", "USD ($)")], attrs={"class": "form-select"}),
            "lead_days": forms.NumberInput(attrs={"class": "form-control", "min": "1", "max": "180", "placeholder": "10"}),
            "quality_grade": forms.TextInput(attrs={"class": "form-control", "placeholder": "ISO 9001 / EAC / 一级品"}),
            "specs_ru": forms.TextInput(attrs={"class": "form-control"}),
            "specs_cn": forms.TextInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk and not self.initial.get("unit"):
            self.initial["unit"] = ""

    def clean_hs_code(self):
        hs = (self.cleaned_data.get("hs_code") or "").strip()
        if hs and (not hs.isdigit() or not (6 <= len(hs) <= 10)):
            raise forms.ValidationError("Код ТН ВЭД должен содержать 6–10 цифр (например, 5201009000). / 海关 HS 编码应为 6–10 位纯数字（如 5201009000）。")
        return hs

    def clean_moq(self):
        moq = self.cleaned_data.get("moq")
        if moq is not None and moq <= 0:
            raise forms.ValidationError("MOQ должен быть больше 0 / 最小起订量必须大于 0。")
        return moq

    def clean_photo_file(self):
        f = self.cleaned_data.get("photo_file")
        if not f:
            return None
        ext = os.path.splitext(f.name or "")[1].lower()
        content_type = (getattr(f, "content_type", "") or "").lower()
        if ext not in ALLOWED_IMAGE_EXTS or (content_type and not content_type.startswith("image/")):
            raise forms.ValidationError("Поддерживаются только изображения PNG, JPG, WebP или GIF. / 仅支持上传 PNG、JPG、WebP 或 GIF 格式图片。")
        if f.size > MAX_IMAGE_SIZE_BYTES:
            raise forms.ValidationError("Размер изображения не должен превышать 5 МБ. / 图片大小不能超过 5 MB。")
        return f
