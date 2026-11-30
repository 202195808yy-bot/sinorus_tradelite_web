from rest_framework import serializers, viewsets
from .models import Order, OrderStage


class OrderStageSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderStage
        fields = ("id", "stage_code", "planned_date", "actual_date", "status", "updated_at")


class OrderSerializer(serializers.ModelSerializer):
    stages = OrderStageSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = ("id", "number", "buyer_company", "supplier_company", "total_amount", "currency", "status", "signed_at", "stages")


class OrderViewSet(viewsets.ModelViewSet):
    queryset = Order.objects.select_related("buyer_company", "supplier_company").prefetch_related("stages").order_by("-created_at")
    serializer_class = OrderSerializer
