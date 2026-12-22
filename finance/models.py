from django.db import models
from django.db.models import Q

from accounts.models import User
from orders.models import Order


class Payment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Ожидает оплаты / 待买方付款"
        SUBMITTED = "submitted", "Оплачено покупателем / 买方已付款待核销"
        PARTIAL = "partial", "Частично / 部分到账"
        CONFIRMED = "confirmed", "Подтверждён / 已确认收款"
        DISPUTED = "disputed", "Спор / 争议"
        CANCELLED = "cancelled", "Отменён / 已取消"

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="payments")
    number = models.CharField(max_length=24, unique=True)
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    currency = models.CharField(max_length=3, default="CNY")
    method = models.CharField(max_length=20, default="bank_transfer")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    bank_ref = models.CharField(max_length=64, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payments"
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="chk_payments_amt_pos")]
        indexes = [models.Index(fields=["order", "status"])]
        verbose_name = "Платёж"
        verbose_name_plural = "Платежи"

    def __str__(self):
        return f"{self.number} ({self.amount} {self.currency})"


def ensure_order_payment(order: Order):
    """Idempotently create the primary goods invoice (INV-...) for an order if missing."""
    if not order or not order.pk or not order.total_amount or order.total_amount <= 0:
        return None
    existing = order.payments.exclude(number__startswith="FRT-").first()
    if existing:
        return existing
    from django.utils import timezone
    year = (order.signed_at or order.created_at or timezone.now()).year
    base_num = f"INV-{year}-{order.pk:04d}"
    num = base_num
    suffix = 1
    while Payment.objects.filter(number=num).exists():
        num = f"{base_num}-{suffix}"
        suffix += 1
    return Payment.objects.create(
        order=order,
        number=num,
        amount=order.total_amount,
        currency=order.currency or "CNY",
        method="bank_transfer",
        status=Payment.Status.PENDING,
    )
