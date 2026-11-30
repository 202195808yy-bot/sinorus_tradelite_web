from django.db import models
from django.db.models import F, Q

from accounts.models import Company, User
from procurement.models import Offer, Request


class Order(models.Model):
    class Status(models.TextChoices):
        CREATED = "created", "Создан / 已创建"
        IN_PROGRESS = "in_progress", "В работе / 履约中"
        SHIPPED = "shipped", "Отгружен / 已发运"
        CUSTOMS = "customs", "Таможня / 清关中"
        DELIVERED = "delivered", "Доставлен / 已送达"
        COMPLETED = "completed", "Завершён / 已结清"
        DISPUTED = "disputed", "Спор / 争议"
        CANCELLED = "cancelled", "Отменён / 已取消"

    number = models.CharField(max_length=24, unique=True)
    request = models.OneToOneField(Request, on_delete=models.PROTECT, related_name="order")
    offer = models.OneToOneField(Offer, on_delete=models.PROTECT, related_name="order")
    buyer = models.ForeignKey(User, on_delete=models.PROTECT, related_name="buyer_orders")
    supplier = models.ForeignKey(User, on_delete=models.PROTECT, related_name="supplier_orders")
    buyer_company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="buy_orders")
    supplier_company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="sell_orders")
    total_amount = models.DecimalField(max_digits=16, decimal_places=2)
    currency = models.CharField(max_length=3, default="CNY")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.CREATED)
    version = models.PositiveIntegerField(default=1)
    signed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "orders"
        constraints = [
            models.CheckConstraint(condition=Q(total_amount__gte=0), name="chk_orders_total_nonneg"),
            models.CheckConstraint(condition=~Q(buyer_company=F("supplier_company")), name="chk_orders_diff_companies"),
        ]
        indexes = [models.Index(fields=["buyer_company", "status", "-updated_at"])]
        verbose_name = "Заказ"
        verbose_name_plural = "Заказы"

    def __str__(self):
        return f"{self.number} ({self.total_amount} {self.currency})"


class OrderStage(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Ожидает / 待执行"
        IN_PROGRESS = "in_progress", "Выполняется / 进行中"
        COMPLETED = "completed", "Выполнен / 已完成"
        DELAYED = "delayed", "Задержка / 延误"
        INCIDENT = "incident", "Инцидент / 异常"

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="stages")
    stage_code = models.CharField(max_length=24)
    planned_date = models.DateField()
    actual_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "order_stages"
        constraints = [models.UniqueConstraint(fields=["order", "stage_code"], name="uq_order_stage_code")]
        verbose_name = "Этап заказа"
        verbose_name_plural = "Этапы заказов"

    def __str__(self):
        return f"{self.order.number} [{self.stage_code}: {self.status}]"


class Incident(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="incidents")
    reporter = models.ForeignKey(User, on_delete=models.PROTECT)
    incident_type = models.CharField(max_length=32)
    description = models.TextField()
    photo_url = models.URLField(blank=True)
    status = models.CharField(max_length=20, default="open")
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "incidents"
        indexes = [models.Index(fields=["order", "status"])]
        verbose_name = "Инцидент"
        verbose_name_plural = "Инциденты"

    def __str__(self):
        return f"Incident #{self.pk} ({self.order.number})"
