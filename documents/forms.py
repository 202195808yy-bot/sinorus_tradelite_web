from django import forms
from .models import Document


class DocumentUploadForm(forms.ModelForm):
    class Meta:
        model = Document
        fields = ["doc_type", "shipment", "file", "expires_at"]
        widgets = {
            "doc_type": forms.Select(attrs={"class": "form-select"}),
            "shipment": forms.Select(attrs={"class": "form-select"}),
            "file": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "expires_at": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
        }
