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

        from sinorus_tradelite.celery import enqueue_task
        from .tasks import sync_payment_to_1c_async

        enqueue_task(sync_payment_to_1c_async, payment.id)

        return Response(PaymentSerializer(payment).data)


class Erp1CSyncOrderAPIView(APIView):
    """N10 — Trigger 1C:Enterprise order & reconciliation sync (finance / admin only)."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        role = getattr(request.user, "role_code", "")
        if role not in ("finance", "admin"):
            return Response(
                {"detail": "Синхронизация с 1С доступна только финансовому специалисту или администратору. / 仅财务专员或管理员可执行 1C 同步。"},
                status=status.HTTP_403_FORBIDDEN,
            )
        order_id = request.data.get("order_id") or request.data.get("order")
        if not order_id:
            return Response({"detail": "order_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        from orders.models import Order
        from .erp_1c import push_order_to_1c

        order = (
            Order.objects.select_related("buyer_company", "supplier_company")
            .prefetch_related("payments")
            .filter(pk=order_id)
            .first()
        )
        if order is None:
            return Response({"detail": "Order not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(push_order_to_1c(order, actor=request.user), status=status.HTTP_200_OK)


class Erp1CSyncPaymentAPIView(APIView):
    """N10 — Trigger 1C:Enterprise payment settlement sync (finance / admin only)."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        role = getattr(request.user, "role_code", "")
        if role not in ("finance", "admin"):
            return Response(
                {"detail": "Синхронизация с 1С доступна только финансовому специалисту или администратору. / 仅财务专员或管理员可执行 1C 同步。"},
                status=status.HTTP_403_FORBIDDEN,
            )
        payment_id = request.data.get("payment_id") or request.data.get("payment")
        if not payment_id:
            return Response({"detail": "payment_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        from .erp_1c import push_payment_to_1c

        payment = (
            Payment.objects.select_related("order", "order__buyer_company", "order__supplier_company")
            .filter(pk=payment_id)
            .first()
        )
        if payment is None:
            return Response({"detail": "Payment not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(push_payment_to_1c(payment, actor=request.user), status=status.HTTP_200_OK)


class PaymentGatewayWebhookAPIView(APIView):
    """N11 — PCI-DSS HTTPS payment gateway callback endpoint with HMAC-SHA256 verification."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        from .gateway import process_gateway_webhook, verify_webhook_signature

        sig_header = request.META.get("HTTP_X_PAYMENT_SIGNATURE", "")
        raw_body = request.body or b""
        if not verify_webhook_signature(raw_body, sig_header):
            return Response(
                {"detail": "Invalid or missing X-Payment-Signature."},
                status=status.HTTP_403_FORBIDDEN,
            )

        ip_address = (request.META.get("HTTP_X_FORWARDED_FOR") or request.META.get("REMOTE_ADDR") or "").split(",")[0].strip() or None
        payload = request.data if isinstance(request.data, dict) else {}
        result, http_status = process_gateway_webhook(payload, ip_address=ip_address)
        return Response(result, status=http_status)
