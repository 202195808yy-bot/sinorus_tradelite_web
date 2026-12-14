from django import forms
from procurement.forms import UNIT_WIDGET_ATTRS
from .models import Product


class ProductForm(forms.ModelForm):
    photo_url = forms.URLField(
        required=False,
        assume_scheme="https",
        label="Ссылка на фото / 商品图片链接（可选）",
        widget=forms.URLInput(attrs={"class": "form-control", "placeholder": "https://..."}),
    )

    class Meta:
        model = Product
        fields = ["category", "title_ru", "title_cn", "hs_code", "unit", "moq", "photo_url"]
        labels = {
            "category": "Категория / 商品分类",
            "title_ru": "Наименование (RU) / 俄文品名",
            "title_cn": "Наименование (CN) / 中文品名",
            "hs_code": "Код ТН ВЭД / HS 编码",
            "unit": "Единица изм. / 计量单位",
            "moq": "Минимальный заказ (MOQ) / 最小起订量",
        }
        widgets = {
            "category": forms.Select(attrs={"class": "form-select"}),
            "title_ru": forms.TextInput(attrs={"class": "form-control"}),
            "title_cn": forms.TextInput(attrs={"class": "form-control"}),
            "hs_code": forms.TextInput(attrs={"class": "form-control", "placeholder": "5201009000"}),
            "unit": forms.TextInput(attrs=UNIT_WIDGET_ATTRS),
            "moq": forms.NumberInput(attrs={"class": "form-control", "step": "0.001", "min": "0.001"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk and not self.initial.get("unit"):
            self.initial["unit"] = ""

    def clean_moq(self):
        moq = self.cleaned_data.get("moq")
        if moq is not None and moq <= 0:
            raise forms.ValidationError("MOQ должен быть больше 0 / 最小起订量必须大于 0。")
        return moq
