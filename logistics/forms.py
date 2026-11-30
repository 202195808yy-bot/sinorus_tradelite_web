from django import forms
from .models import TrackingEvent


class TrackingEventForm(forms.ModelForm):
    class Meta:
        model = TrackingEvent
        fields = ["location", "status_code"]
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
