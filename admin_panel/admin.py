from django.contrib import admin
from .models import AuditLog, SyncLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("actor", "action", "target_model", "target_id", "created_at")
    readonly_fields = ("actor", "action", "target_model", "target_id", "details", "ip_address", "created_at")


@admin.register(SyncLog)
class SyncLogAdmin(admin.ModelAdmin):
    list_display = ("operation_uid", "user", "entity", "operation", "status", "server_ts")
    readonly_fields = ("operation_uid", "device", "user", "entity", "entity_id", "operation", "payload", "server_ts")
