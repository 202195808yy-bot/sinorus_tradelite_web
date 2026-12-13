from django import forms
from .models import Incident


class IncidentForm(forms.ModelForm):
    photo_url = forms.URLField(
        required=False,
        assume_scheme="https",
        label="Ссылка на фото / 现场照片链接（可选）",
        widget=forms.URLInput(attrs={"class": "form-control", "placeholder": "https://..."}),
    )

    class Meta:
        model = Incident
        fields = ["incident_type", "description", "photo_url"]
        labels = {
            "incident_type": "Тип инцидента / 异常类型",
            "description": "Описание проблемы / 异常说明",
        }
        widgets = {
            "incident_type": forms.Select(
                choices=[
                    ("damage", "Повреждение груза / 货物受损"),
                    ("delay", "Задержка на границе / 口岸延误"),
                    ("doc_mismatch", "Расхождение в документах / 单证不符"),
                    ("packaging_check", "Проверка упаковки / 包装复核"),
                    ("other", "Прочее / 其他异常"),
                ],
                attrs={"class": "form-select"},
            ),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }
