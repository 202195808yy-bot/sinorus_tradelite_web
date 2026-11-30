import uuid
from django.db import models

from accounts.models import Device, User


class AuditLog(models.Model):
    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=64)
    target_model = models.CharField(max_length=40)
    target_id = models.BigIntegerField(null=True, blank=True)
    details = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "audit_logs"
        indexes = [models.Index(fields=["target_model", "-created_at"])]
        verbose_name = "Запись аудита"
        verbose_name_plural = "Журнал аудита"


class SyncLog(models.Model):
    operation_uid = models.UUIDField(default=uuid.uuid4, unique=True)
    device = models.ForeignKey(Device, on_delete=models.SET_NULL, null=True, blank=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    entity = models.CharField(max_length=40)
    entity_id = models.BigIntegerField(null=True, blank=True)
    operation = models.CharField(max_length=6)
    base_version = models.PositiveIntegerField(null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    client_ts = models.DateTimeField(null=True, blank=True)
    server_ts = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=16, default="applied")

    class Meta:
        db_table = "sync_log"
        indexes = [models.Index(fields=["user", "-server_ts"])]
        verbose_name = "Журнал синхронизации"
        verbose_name_plural = "Журнал синхронизации"
