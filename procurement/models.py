import uuid
from django.db import models
from django.db.models import Q

from accounts.models import Company, User


class Request(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик / 草稿"
        OPEN = "open", "Открыт / 开放"
        QUOTED = "quoted", "Есть предложения / 已报价"
        CONFIRMED = "confirmed", "Подтверждён / 已确认"
        CLOSED = "closed", "Закрыт / 已关闭"
        CANCELLED = "cancelled", "Отменён / 已取消"

    client_uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    number = models.CharField(max_length=24, unique=True)
    buyer = models.ForeignKey(User, on_delete=models.PROTECT, related_name="requests")
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="requests")
    title = models.CharField(max_length=200)
    title_translated = models.CharField(max_length=240, blank=True, default="")
    category_code = models.CharField(max_length=32)
    qty = models.DecimalField(max_digits=12, decimal_places=3)
    qty_min = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    qty_max = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    unit = models.CharField(max_length=12, default="шт.")
    target_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, default="CNY")
    incoterms = models.CharField(max_length=8, blank=True, default="FOB")
    deadline = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "requests"
        constraints = [models.CheckConstraint(condition=Q(qty__gt=0), name="chk_requests_qty_pos")]
        indexes = [models.Index(fields=["buyer", "status"])]
        verbose_name = "Запрос цены (RFQ)"
        verbose_name_plural = "Запросы цены (RFQ)"

    def __str__(self):
        return f"{self.number} — {self.title}"


class Offer(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик / 草稿"
        SENT = "sent", "Отправлено / 已提交"
        ACCEPTED = "accepted", "Принято / 已选定"
        REJECTED = "rejected", "Отклонено / 已拒绝"
        EXPIRED = "expired", "Истекло / 已过期"

    client_uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    request = models.ForeignKey(Request, on_delete=models.CASCADE, related_name="offers")
    supplier = models.ForeignKey(User, on_delete=models.PROTECT, related_name="offers")
    supplier_company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="offers")
    price = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, default="CNY")
    moq = models.DecimalField(max_digits=12, decimal_places=3)
    lead_days = models.PositiveSmallIntegerField()
    incoterms = models.CharField(max_length=8, default="FOB")
    valid_until = models.DateField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SENT)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "offers"
        constraints = [
            models.CheckConstraint(condition=Q(price__gt=0) & Q(moq__gt=0), name="chk_offers_pos"),
        ]
        indexes = [models.Index(fields=["request", "price"])]
        verbose_name = "Предложение поставщика"
        verbose_name_plural = "Предложения поставщиков"

    def __str__(self):
        return f"Offer #{self.pk} ({self.price} {self.currency})"
