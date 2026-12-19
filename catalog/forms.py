from django import forms
from procurement.forms import UNIT_WIDGET_ATTRS
from .models import Product


class ProductForm(forms.ModelForm):
    photo_url = forms.CharField(
        required=False,
        max_length=500,
        label="Ссылка на фото / 商品图片链接（可选）",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "/static/img/catalog/... 或 https://..."}),
    )

    class Meta:
        model = Product
        fields = ["category", "title_ru", "title_cn", "hs_code", "unit", "moq", "quality_grade", "specs_ru", "specs_cn", "photo_url"]
        labels = {
            "category": "Категория / 商品分类",
            "title_ru": "Наименование (RU) / 俄文品名",
            "title_cn": "Наименование (CN) / 中文品名",
            "hs_code": "Код ТН ВЭД / HS 编码",
            "unit": "Единица изм. / 计量单位",
            "moq": "Минимальный заказ (MOQ) / 最小起订量",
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
