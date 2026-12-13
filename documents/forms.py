from django import forms
from .models import Document


class DocumentUploadForm(forms.ModelForm):
    class Meta:
        model = Document
        fields = ["doc_type", "shipment", "file", "expires_at"]
        labels = {
            "doc_type": "Тип документа / 单证类型",
            "shipment": "Партия отгрузки / 关联运单（可选）",
            "file": "Файл документа (PDF/JPG/PNG) / 上传单证文件",
            "expires_at": "Срок действия до / 证书有效期至（可选）",
        }
        widgets = {
            "doc_type": forms.Select(attrs={"class": "form-select"}),
            "shipment": forms.Select(attrs={"class": "form-select"}),
            "file": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "expires_at": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
        }

    def __init__(self, *args, order=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["shipment"].required = False
        if order is not None:
            self.fields["shipment"].queryset = order.shipments.all().order_by("-updated_at")
