from rest_framework import serializers, viewsets
from .models import Shipment, TrackingEvent


class TrackingEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = TrackingEvent
        fields = ("id", "event_at", "location", "status_code", "source")


class ShipmentSerializer(serializers.ModelSerializer):
    events = TrackingEventSerializer(many=True, read_only=True)

    class Meta:
        model = Shipment
        fields = ("id", "number", "order", "carrier", "vehicle_no", "tracking_no", "status", "events")


class ShipmentViewSet(viewsets.ModelViewSet):
    queryset = Shipment.objects.select_related("order", "carrier").prefetch_related("events")
    serializer_class = ShipmentSerializer
