import uuid
from django.db import models
from django.db.models import Q

from accounts.models import User
from logistics.models import Shipment
from orders.models import Order


class DocumentType(models.Model):
    code = models.CharField(max_length=24, unique=True)
    name_ru = models.CharField(max_length=120)
    name_cn = models.CharField(max_length=120)
    is_required = models.BooleanField(default=True)

    class Meta:
        db_table = "document_types"
        verbose_name = "Тип документа"
        verbose_name_plural = "Типы документов"

    def __str__(self):
        return f"{self.code} — {self.name_ru} / {self.name_cn}"


class Document(models.Model):
    client_uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="documents")
    shipment = models.ForeignKey(Shipment, on_delete=models.SET_NULL, null=True, blank=True)
    doc_type = models.ForeignKey(DocumentType, on_delete=models.PROTECT)
    file = models.FileField(upload_to="trade_docs/%Y/%m/", blank=True)
    file_url = models.TextField(blank=True)
    file_hash = models.CharField(max_length=64)
    size_kb = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=20, default="uploaded")
    expires_at = models.DateField(null=True, blank=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="uploaded_docs")
    uploaded_at = models.DateTimeField(auto_now_add=True)
    verified_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="verified_docs")
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "documents"
        constraints = [
            models.UniqueConstraint(fields=["order", "doc_type", "file_hash"], name="uq_doc_order_type_hash"),
            models.CheckConstraint(condition=Q(size_kb__gt=0), name="chk_docs_size_pos"),
        ]
        indexes = [models.Index(fields=["order", "status"]), models.Index(fields=["expires_at"])]
        verbose_name = "Документ"
        verbose_name_plural = "Документы"

    def __str__(self):
        return f"{self.order.number} — {self.doc_type.code}"
