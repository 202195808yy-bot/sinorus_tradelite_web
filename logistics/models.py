import uuid
from django.db import models
from django.db.models import F, Q

from accounts.models import Company, User
from orders.models import Order


class Shipment(models.Model):
    client_uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="shipments")
    number = models.CharField(max_length=24, unique=True)
    carrier = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="carried_shipments")
    vehicle_no = models.CharField(max_length=20, blank=True)
    departure_at = models.DateTimeField(null=True, blank=True)
    arrival_at = models.DateTimeField(null=True, blank=True)
    tracking_no = models.CharField(max_length=40, unique=True, null=True, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT)
    status = models.CharField(max_length=20, default="prepared")
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "shipments"
        constraints = [
            models.CheckConstraint(
                condition=Q(arrival_at__isnull=True) | Q(departure_at__isnull=True) | Q(arrival_at__gte=F("departure_at")),
                name="chk_shipments_dates",
            ),
        ]
        verbose_name = "Партия отгрузки"
        verbose_name_plural = "Партии отгрузки"

    def __str__(self):
        return f"{self.number} ({self.status})"


class TrackingEvent(models.Model):
    client_uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    shipment = models.ForeignKey(Shipment, on_delete=models.CASCADE, related_name="events")
    event_at = models.DateTimeField(auto_now_add=True)
    location = models.CharField(max_length=150)
    status_code = models.CharField(max_length=24)
    source = models.CharField(max_length=20, default="web")
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "tracking_events"
        indexes = [models.Index(fields=["shipment", "-event_at"])]
        verbose_name = "Событие трекинга"
        verbose_name_plural = "События трекинга"

    def __str__(self):
        return f"{self.shipment.number}: {self.location}"
