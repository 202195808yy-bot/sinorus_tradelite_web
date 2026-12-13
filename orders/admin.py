from django.contrib import admin
from .models import Incident, Order, OrderStage


class OrderStageInline(admin.TabularInline):
    model = OrderStage
    extra = 0


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("number", "buyer_company", "supplier_company", "total_amount", "currency", "status", "created_at")
    list_filter = ("status", "currency")
    search_fields = ("number", "buyer_company__name_ru", "supplier_company__name_ru")
    inlines = [OrderStageInline]


@admin.register(OrderStage)
class OrderStageAdmin(admin.ModelAdmin):
    list_display = ("order", "stage_code", "planned_date", "actual_date", "status", "actor")
    list_filter = ("status", "stage_code")
    search_fields = ("order__number",)


@admin.register(Incident)
class IncidentAdmin(admin.ModelAdmin):
    list_display = ("id", "order", "incident_type", "reporter", "status", "created_at")
    list_filter = ("status", "incident_type")
    search_fields = ("order__number", "description")
