from django import forms
from .models import Message


class MessageForm(forms.ModelForm):
    class Meta:
        model = Message
        fields = ["body_original", "src_lang", "dst_lang"]
        widgets = {
            "body_original": forms.Textarea(attrs={"class": "form-control", "rows": 2, "placeholder": "Введите сообщение / 请输入消息..."}),
            "src_lang": forms.Select(choices=[("ru-RU", "RU"), ("zh-CN", "ZH")], attrs={"class": "form-select form-select-sm"}),
            "dst_lang": forms.Select(choices=[("zh-CN", "ZH"), ("ru-RU", "RU")], attrs={"class": "form-select form-select-sm"}),
        }
