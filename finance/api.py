from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Payment


class PaymentSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(source="order.number", read_only=True)

    class Meta:
        model = Payment
        fields = ("id", "order", "order_number", "number", "amount", "currency", "method", "status", "bank_ref", "paid_at")


class PaymentViewSet(viewsets.ModelViewSet):
    queryset = Payment.objects.select_related("order").order_by("-updated_at")
    serializer_class = PaymentSerializer

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        payment = self.get_object()
        payment.status = "confirmed"
        payment.paid_at = timezone.now()
        payment.bank_ref = request.data.get("bank_ref", payment.bank_ref)
        payment.confirmed_by = request.user
        payment.version += 1
        payment.save()
        return Response(PaymentSerializer(payment).data)
