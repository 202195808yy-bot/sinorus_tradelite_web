from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Shipment, TrackingEvent


class TrackingEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = TrackingEvent
        fields = ("id", "shipment", "event_at", "location", "status_code", "source")


class ShipmentSerializer(serializers.ModelSerializer):
    events = TrackingEventSerializer(many=True, read_only=True)
    order_number = serializers.CharField(source="order.number", read_only=True)
    carrier_name_ru = serializers.CharField(source="carrier.name_ru", read_only=True)

    class Meta:
        model = Shipment
        fields = ("id", "number", "order", "order_number", "carrier", "carrier_name_ru", "vehicle_no", "tracking_no", "status", "events")


class ShipmentViewSet(viewsets.ModelViewSet):
    queryset = Shipment.objects.select_related("order", "carrier").prefetch_related("events").order_by("-updated_at")
    serializer_class = ShipmentSerializer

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
