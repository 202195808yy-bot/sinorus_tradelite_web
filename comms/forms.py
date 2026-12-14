from django import forms
from .models import Message


class MessageForm(forms.ModelForm):
    class Meta:
        model = Message
        fields = ["body_original", "src_lang", "dst_lang"]
        labels = {
            "body_original": "Сообщение / 消息内容",
            "src_lang": "Язык оригинала / 源语言",
            "dst_lang": "Язык перевода / 目标语言",
        }
        widgets = {
            "body_original": forms.Textarea(
                attrs={"class": "form-control", "rows": 3, "placeholder": "Введите сообщение / 请输入消息..."}
            ),
            "src_lang": forms.Select(choices=[("ru-RU", "Русский / 俄语"), ("zh-CN", "Китайский / 中文")], attrs={"class": "form-select form-select-sm"}),
            "dst_lang": forms.Select(choices=[("zh-CN", "Китайский / 中文"), ("ru-RU", "Русский / 俄语")], attrs={"class": "form-select form-select-sm"}),
        }
