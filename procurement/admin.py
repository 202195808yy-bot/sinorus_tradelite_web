from django.contrib import admin
from .models import Offer, Request


@admin.register(Request)
class RequestAdmin(admin.ModelAdmin):
    list_display = ("number", "title", "buyer", "qty", "currency", "status", "deadline")
    list_filter = ("status", "currency")


@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display = ("request", "supplier_company", "price", "currency", "lead_days", "status")
    list_filter = ("status", "currency")
