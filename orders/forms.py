from django import forms
from .models import Incident


class IncidentForm(forms.ModelForm):
    class Meta:
        model = Incident
        fields = ["incident_type", "description", "photo_url"]
        widgets = {
            "incident_type": forms.Select(
                choices=[
                    ("damage", "Повреждение груза / 货物受损"),
                    ("delay", "Задержка на границе / 口岸延误"),
                    ("doc_mismatch", "Расхождение в документах / 单证不符"),
                ],
                attrs={"class": "form-select"},
            ),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "photo_url": forms.URLInput(attrs={"class": "form-control"}),
        }
