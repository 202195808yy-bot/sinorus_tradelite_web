from django.contrib import admin
from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("number", "order", "amount", "currency", "status", "paid_at")
    list_filter = ("status", "currency")
