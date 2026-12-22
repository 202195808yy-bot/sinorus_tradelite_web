from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .fx import get_live_fx_rates
from .models import Payment


class FxRatesAPIView(APIView):
    """Live CNY / RUB / USD exchange rates (CBR primary, ER-API secondary, 1h cache)."""

    permission_classes = [AllowAny]

    def get(self, request):
        force = str(request.query_params.get("refresh", "")).lower() in ("1", "true", "yes")
        return Response(get_live_fx_rates(force_refresh=force))


class PaymentSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(source="order.number", read_only=True)

    class Meta:
        model = Payment
        fields = ("id", "order", "order_number", "number", "amount", "currency", "method", "status", "bank_ref", "paid_at")


class PaymentViewSet(viewsets.ModelViewSet):
    queryset = Payment.objects.select_related("order", "order__buyer_company", "order__supplier_company").order_by("-updated_at")
    serializer_class = PaymentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        role = getattr(user, "role_code", "")
        if role in ("buyer", "supplier", "finance"):
            if not user.company_id:
                return qs.none()
            qs = qs.filter(
                Q(order__buyer_company_id=user.company_id)
                | Q(order__supplier_company_id=user.company_id)
            )
        elif role == "admin":
            loc = (getattr(user, "locale", "") or "").lower()
            if loc.startswith("zh"):
                qs = qs.filter(Q(order__buyer_company__country="CN") | Q(order__supplier_company__country="CN"))
            elif loc.startswith("ru"):
                qs = qs.filter(Q(order__buyer_company__country="RU") | Q(order__supplier_company__country="RU"))
        else:
            return qs.none()

        order_id = self.request.query_params.get("order")
        if order_id:
            qs = qs.filter(order_id=order_id)
        return qs

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        role = getattr(request.user, "role_code", "")
        if role not in ("finance", "admin"):
            return Response(
                {"detail": "Подтверждение оплаты доступно только финансовому специалисту или администратору. / 仅财务专员或管理员可确认付款结算。"},
                status=status.HTTP_403_FORBIDDEN,
            )
        payment = self.get_object()
        payment.status = "confirmed"
        payment.paid_at = timezone.now()
        payment.bank_ref = request.data.get("bank_ref", payment.bank_ref)
        payment.confirmed_by = request.user
        payment.version += 1
        payment.save()

        # Auto-complete SETTLED stage if all prior stages (including DELIVERED) are already completed
        order = payment.order
        settled_stage = order.stages.filter(stage_code="SETTLED").first()
        if settled_stage and settled_stage.status != "completed":
            has_uncompleted_prev = order.stages.exclude(pk=settled_stage.pk).exclude(status="completed").exists()
            if not has_uncompleted_prev:
                from django.utils import timezone
                settled_stage.status = "completed"
                settled_stage.actual_date = timezone.localdate()
                settled_stage.actor = request.user
                settled_stage.version += 1
                settled_stage.save()
                order.status = "completed"
                order.version += 1
                order.save(update_fields=["status", "version", "updated_at"])

        return Response(PaymentSerializer(payment).data)
