from django import forms
from .models import Payment


class PaymentConfirmForm(forms.ModelForm):
    class Meta:
        model = Payment
        fields = ["order", "number", "amount", "currency", "method", "bank_ref"]
        labels = {
            "order": "Заказ / 关联订单",
            "number": "Номер счёта / 账单编号",
            "amount": "Сумма / 金额",
            "currency": "Валюта / 币种",
            "method": "Способ оплаты / 结算方式",
            "bank_ref": "Банковский референс / 银行流水号（可选）",
        }
        widgets = {
            "order": forms.Select(attrs={"class": "form-select"}),
            "number": forms.TextInput(attrs={"class": "form-control", "placeholder": "INV-2026-001"}),
            "amount": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01"}),
            "currency": forms.Select(choices=[("CNY", "CNY"), ("RUB", "RUB"), ("USD", "USD")], attrs={"class": "form-select"}),
            "method": forms.Select(
                choices=[
                    ("bank_transfer", "Банковский перевод / 银行电汇"),
                    ("cips", "CIPS / 人民币跨境支付系统"),
                    ("letter_of_credit", "Аккредитив (L/C) / 信用证"),
                    ("escrow", "Эскроу / 担保结算"),
                ],
                attrs={"class": "form-select"},
            ),
            "bank_ref": forms.TextInput(attrs={"class": "form-control"}),
        }

    def clean_amount(self):
        amount = self.cleaned_data.get("amount")
        if amount is not None and amount <= 0:
            raise forms.ValidationError("Сумма платежа должна быть больше 0 / 付款金额必须大于 0。")
        return amount

    def clean_number(self):
        number = self.cleaned_data["number"].strip()
        if Payment.objects.filter(number=number).exists():
            raise forms.ValidationError("Счёт с таким номером уже существует / 该账单编号已存在。")
        return number
