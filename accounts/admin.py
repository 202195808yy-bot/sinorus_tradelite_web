from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import Company, Consent, Device, Role, User


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ("code", "name_ru", "name_cn")


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ("name_ru", "name_cn", "inn", "country", "verified_at")
    list_filter = ("country",)
    search_fields = ("name_ru", "name_cn", "inn")


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "full_name", "email", "role", "company", "is_active")
    list_filter = ("role", "is_active")
    fieldsets = BaseUserAdmin.fieldsets + (
        ("SinoRus TradeLite", {"fields": ("full_name", "phone", "role", "company", "locale")}),
    )


@admin.register(Consent)
class ConsentAdmin(admin.ModelAdmin):
    list_display = ("user", "purpose", "doc_version", "granted_at", "revoked_at")
    list_filter = ("purpose",)


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ("user", "platform", "os_version", "app_version", "last_seen_at")
