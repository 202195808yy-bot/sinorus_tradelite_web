from rest_framework import serializers, viewsets
from .models import Payment


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ("id", "order", "number", "amount", "currency", "method", "status", "bank_ref", "paid_at")


class PaymentViewSet(viewsets.ModelViewSet):
    queryset = Payment.objects.select_related("order").order_by("-updated_at")
    serializer_class = PaymentSerializer
