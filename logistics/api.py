import random
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from comms.models import Notification
from .models import Shipment, TrackingEvent


class TrackingEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = TrackingEvent
        fields = ("id", "shipment", "event_at", "location", "status_code", "source", "payload")


class ShipmentSerializer(serializers.ModelSerializer):
    events = TrackingEventSerializer(many=True, read_only=True)
    order_number = serializers.CharField(source="order.number", read_only=True)
    carrier_name_ru = serializers.CharField(source="carrier.name_ru", read_only=True)

    class Meta:
        model = Shipment
        fields = (
            "id", "number", "order", "order_number", "carrier", "carrier_name_ru",
            "vehicle_no", "tracking_no", "departure_at", "status", "events",
        )
        read_only_fields = ("number", "carrier")


class ShipmentViewSet(viewsets.ModelViewSet):
    queryset = Shipment.objects.select_related("order", "carrier").prefetch_related("events").order_by("-updated_at")
    serializer_class = ShipmentSerializer

    def perform_create(self, serializer):
        user = self.request.user
        if getattr(user, "role_code", "") not in ("supplier", "logistics", "admin"):
            raise PermissionDenied("Only suppliers (R2) or logistics operators (R3) can dispatch shipments.")
        now = timezone.now()
        num = f"SHP-{now.year}-{random.randint(1000, 9999)}"
        while Shipment.objects.filter(number=num).exists():
            num = f"SHP-{now.year}-{random.randint(1000, 9999)}"
        carrier = user.company
        if carrier is None:
            from accounts.models import Company
            carrier = Company.objects.first()
        shipment = serializer.save(
            number=num,
            carrier=carrier,
            created_by=user,
            status="in_transit",
            departure_at=serializer.validated_data.get("departure_at") or now,
        )
        shipped_qty = (self.request.data.get("shipped_qty") or "").strip()
        doc_ref = (self.request.data.get("doc_ref") or "").strip()
        TrackingEvent.objects.create(
            shipment=shipment,
            location=f"Отгрузка партии {shipment.number}" + (f" · {shipped_qty}" if shipped_qty else ""),
            status_code="DEPARTED",
            source="mobile",
            created_by=user,
            payload={"shipped_qty": shipped_qty, "doc_ref": doc_ref},
        )
        if shipment.order.buyer_id and shipment.order.buyer_id != user.pk:
            Notification.objects.create(
                user=shipment.order.buyer,
                order=shipment.order,
                ntype="shipment",
                title=f"Партия {shipment.number} отгружена / 订单批次已发货：{shipment.number}",
                body=f"Заказ {shipment.order.number}" + (f" · Кол-во/数量: {shipped_qty}" if shipped_qty else "") + (f" · Док/单证: {doc_ref}" if doc_ref else ""),
            )

    @action(detail=True, methods=["post"])
    def add_event(self, request, pk=None):
        shipment = self.get_object()
        event = TrackingEvent.objects.create(
            shipment=shipment,
            location=request.data.get("location", "Checkpoint"),
            status_code=request.data.get("status_code", "IN_TRANSIT"),
            source=request.data.get("source", "mobile"),
            created_by=request.user,
        )
        return Response(TrackingEventSerializer(event).data, status=status.HTTP_201_CREATED)
