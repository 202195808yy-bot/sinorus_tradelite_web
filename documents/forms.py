from django import forms
from .models import Document
from .rules import allowed_doc_types_for_role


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

    def __init__(self, *args, order=None, role_code=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["shipment"].required = False
        if role_code is not None:
            self.fields["doc_type"].queryset = allowed_doc_types_for_role(role_code)
        if order is not None:
            qs = order.shipments.all().order_by("-updated_at")
            self.fields["shipment"].queryset = qs
            if qs.exists():
                self.fields["shipment"].empty_label = "— Не привязывать к отгрузке / 不关联运单（留空） —"
            else:
                self.fields["shipment"].empty_label = "Нет отгрузок по заказу (можно оставить пустым) / 当前订单暂无运单（可留空直接上传）"
