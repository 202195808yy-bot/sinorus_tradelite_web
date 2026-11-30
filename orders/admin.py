from django.contrib import admin
from .models import Incident, Order, OrderStage


class OrderStageInline(admin.TabularInline):
    model = OrderStage
    extra = 0


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("number", "buyer_company", "supplier_company", "total_amount", "currency", "status")
    list_filter = ("status", "currency")
    inlines = [OrderStageInline]


admin.site.register(Incident)
