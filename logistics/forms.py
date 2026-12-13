from django import forms
from orders.models import Order
from .models import Shipment, TrackingEvent


class ShipmentCreateForm(forms.ModelForm):
    class Meta:
        model = Shipment
        fields = ["order", "vehicle_no", "tracking_no"]
        labels = {
            "order": "Заказ / 关联订单",
            "vehicle_no": "Номер ТС / 车牌号或集装箱号",
            "tracking_no": "Трек-номер / 跨境运单号（可选）",
        }
        widgets = {
            "order": forms.Select(attrs={"class": "form-select"}),
            "vehicle_no": forms.TextInput(attrs={"class": "form-control", "placeholder": "A482MP 33"}),
            "tracking_no": forms.TextInput(attrs={"class": "form-control", "placeholder": "CN-RU-2026XXXX"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["order"].queryset = Order.objects.exclude(
            status__in=[Order.Status.CANCELLED]
        ).order_by("-created_at")

    def clean_tracking_no(self):
        tracking_no = (self.cleaned_data.get("tracking_no") or "").strip()
        if tracking_no and Shipment.objects.filter(tracking_no=tracking_no).exists():
            raise forms.ValidationError("Трек-номер уже зарегистрирован / 该运单号已存在。")
        return tracking_no or None


class TrackingEventForm(forms.ModelForm):
    class Meta:
        model = TrackingEvent
        fields = ["location", "status_code"]
        labels = {
            "location": "Локация / 节点位置（口岸/仓库）",
            "status_code": "Статус маршрута / 轨迹状态",
        }
        widgets = {
            "location": forms.TextInput(attrs={"class": "form-control", "placeholder": "МАПП Забайкальск / 满洲里口岸"}),
            "status_code": forms.Select(
                choices=[
                    ("DISPATCHED", "Отгружено со склада / 已出库"),
                    ("IN_TRANSIT", "В пути / 在途"),
                    ("AT_BORDER", "На пункте пропуска / 到达口岸"),
                    ("BORDER_CLEARED", "Таможня пройдена / 已放行"),
                    ("DELIVERED", "Доставлено / 已签收"),
                ],
                attrs={"class": "form-select"},
            ),
        }
