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
    buyer_company_id = serializers.IntegerField(source="order.buyer_company_id", read_only=True)
    supplier_company_id = serializers.IntegerField(source="order.supplier_company_id", read_only=True)
    buyer_company_ru = serializers.CharField(source="order.buyer_company.name_ru", read_only=True)
    buyer_company_cn = serializers.CharField(source="order.buyer_company.name_cn", read_only=True)
    supplier_company_ru = serializers.CharField(source="order.supplier_company.name_ru", read_only=True)
    supplier_company_cn = serializers.CharField(source="order.supplier_company.name_cn", read_only=True)
    confirmed_by_name = serializers.SerializerMethodField()
    can_submit_payment = serializers.SerializerMethodField()
    can_confirm_receipt = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = (
            "id",
            "order",
            "order_number",
            "buyer_company_id",
            "supplier_company_id",
            "buyer_company_ru",
            "buyer_company_cn",
            "supplier_company_ru",
            "supplier_company_cn",
            "number",
            "amount",
            "currency",
            "method",
            "status",
            "bank_ref",
            "paid_at",
            "confirmed_by_name",
            "can_submit_payment",
            "can_confirm_receipt",
        )

    def get_confirmed_by_name(self, obj):
        if not obj.confirmed_by:
            return ""
        return obj.confirmed_by.full_name or obj.confirmed_by.username

    def get_can_submit_payment(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return False
        if obj.status not in ("pending", "partial", "disputed"):
            return False
        role = getattr(request.user, "role_code", "")
        if role == "admin":
            return True
        return role in ("buyer", "finance") and request.user.company_id == obj.order.buyer_company_id

    def get_can_confirm_receipt(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return False
        if obj.status == "confirmed":
            return False
        role = getattr(request.user, "role_code", "")
        if role == "admin":
            return True
        return (
            role == "finance"
            and request.user.company_id == obj.order.supplier_company_id
            and obj.status in ("submitted", "partial")
        )


class PaymentViewSet(viewsets.ModelViewSet):
    queryset = Payment.objects.select_related(
        "order",
        "order__buyer",
        "order__supplier",
        "order__buyer_company",
        "order__supplier_company",
        "confirmed_by",
    ).order_by("-updated_at")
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

    def _ensure_missing_order_payments(self, user, order_id=None):
        from orders.models import Order
        from .models import ensure_order_payment

        qs = Order.objects.exclude(status=Order.Status.CANCELLED).filter(total_amount__gt=0)
        if order_id:
            qs = qs.filter(pk=order_id)
        role = getattr(user, "role_code", "")
        if role in ("buyer", "supplier", "finance"):
            if not user.company_id:
                return
            qs = qs.filter(Q(buyer_company_id=user.company_id) | Q(supplier_company_id=user.company_id))
        elif role != "admin":
            return

        existing_order_ids = set(
            Payment.objects.filter(order__in=qs)
            .exclude(number__startswith="FRT-")
            .values_list("order_id", flat=True)
        )
        for ord_obj in qs.exclude(id__in=existing_order_ids)[:50]:
            ensure_order_payment(ord_obj)

    def list(self, request, *args, **kwargs):
        self._ensure_missing_order_payments(request.user, request.query_params.get("order"))
        return super().list(request, *args, **kwargs)

    @action(detail=True, methods=["post"], url_path="submit-payment")
    def submit_payment(self, request, pk=None):
        """Step 1 (Buyer / Buyer Finance): submit bank transfer proof (SWIFT/CIPS ref) & notify supplier."""
        payment = self.get_object()
        role = getattr(request.user, "role_code", "")
        is_buyer_side = role in ("buyer", "finance") and request.user.company_id == payment.order.buyer_company_id
        if role != "admin" and not is_buyer_side:
            return Response(
                {"detail": "Отправить платёжное поручение может только покупатель или финансист покупателя. / 仅买方采购商或买方财务可提交付款凭证。"},
                status=status.HTTP_403_FORBIDDEN,
            )
        if payment.status == "confirmed":
            return Response(
                {"detail": "Платёж уже подтверждён. / 该笔付款已完成收款核销。"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        bank_ref = (request.data.get("bank_ref") or "").strip()[:64]
        if not bank_ref:
            return Response(
                {"detail": "Укажите банковский референс (SWIFT / CIPS). / 请填写银行付款流水号（SWIFT / CIPS）。"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        payment.status = "submitted"
        payment.bank_ref = bank_ref
        payment.paid_at = timezone.now()
        payment.version += 1
        payment.save()

        # Notify supplier & supplier-side finance users (including multi-org shared finance) in real time
        from accounts.models import User, UserOrganization
        from comms.models import Notification
        from comms.tasks import dispatch_push_notification_async
        from sinorus_tradelite.celery import enqueue_task

        supplier_recipients = list(
            User.objects.filter(
                company_id=payment.order.supplier_company_id,
                role__code__in=("supplier", "finance"),
            )
        )
        shared_finance_users = User.objects.filter(
            id__in=UserOrganization.objects.filter(
                company_id=payment.order.supplier_company_id,
                role__code="finance",
            ).values_list("user_id", flat=True)
        )
        for sf_user in shared_finance_users:
            if sf_user not in supplier_recipients:
                supplier_recipients.append(sf_user)
        if payment.order.supplier not in supplier_recipients:
            supplier_recipients.append(payment.order.supplier)
        for recipient in supplier_recipients:
            notif = Notification.objects.create(
                user=recipient,
                order=payment.order,
                ntype="payment_submitted",
                title=f"Покупатель оплатил {payment.number} / 买方已付款待核销",
                body=f"Заказ {payment.order.number}: {payment.amount} {payment.currency} · {bank_ref}",
            )
            enqueue_task(dispatch_push_notification_async, notif.id)

        return Response(PaymentSerializer(payment, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        """Step 2 (Supplier Finance / Admin): confirm bank receipt & settle order."""
        payment = self.get_object()
        role = getattr(request.user, "role_code", "")
        is_supplier_finance = role == "finance" and request.user.company_id == payment.order.supplier_company_id
        if role != "admin" and not is_supplier_finance:
            return Response(
                {"detail": "Подтверждение поступления средств доступно только финансисту поставщика или администратору. Покупатель отправляет платёжное поручение. / 仅卖方财务或管理员可确认收款核销；买方请点击「提交付款凭证」。"},
                status=status.HTTP_403_FORBIDDEN,
            )
        if role != "admin" and payment.status == "pending":
            return Response(
                {"detail": "Покупатель ещё не отправил платёжное поручение. / 买方尚未提交付款凭证，请等待买方付款后再核销。"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        payment.status = "confirmed"
        payment.paid_at = payment.paid_at or timezone.now()
        incoming_ref = (request.data.get("bank_ref") or "").strip()[:64]
        if incoming_ref:
            payment.bank_ref = incoming_ref
        payment.confirmed_by = request.user
        payment.version += 1
        payment.save()

        # Auto-complete SETTLED stage if all prior stages (including DELIVERED) are already completed
        order = payment.order
        settled_stage = order.stages.filter(stage_code="SETTLED").first()
        if settled_stage and settled_stage.status != "completed":
            has_uncompleted_prev = order.stages.exclude(pk=settled_stage.pk).exclude(status="completed").exists()
            if not has_uncompleted_prev:
                settled_stage.status = "completed"
                settled_stage.actual_date = timezone.localdate()
                settled_stage.actor = request.user
                settled_stage.version += 1
                settled_stage.save()
                order.status = "completed"
                order.version += 1
                order.save(update_fields=["status", "version", "updated_at"])

        from accounts.models import User
        from comms.models import Notification
        from comms.tasks import dispatch_push_notification_async
        from sinorus_tradelite.celery import enqueue_task
        from .tasks import sync_payment_to_1c_async

        enqueue_task(sync_payment_to_1c_async, payment.id)

        buyer_recipients = list(
            User.objects.filter(
                company_id=payment.order.buyer_company_id,
                role__code__in=("buyer", "finance"),
            )
        )
        if payment.order.buyer not in buyer_recipients:
            buyer_recipients.append(payment.order.buyer)
        for recipient in buyer_recipients:
            notif = Notification.objects.create(
                user=recipient,
                order=payment.order,
                ntype="payment_confirmed",
                title=f"Поставщик подтвердил оплату {payment.number} / 卖方已确认收款",
                body=f"Заказ {payment.order.number}: {payment.amount} {payment.currency} · {payment.bank_ref or 'OK'}",
            )
            enqueue_task(dispatch_push_notification_async, notif.id)

        return Response(PaymentSerializer(payment, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def dispute(self, request, pk=None):
        """Optional Step 2b (Supplier Finance / Admin): flag payment not received yet."""
        payment = self.get_object()
        role = getattr(request.user, "role_code", "")
        is_supplier_finance = role == "finance" and request.user.company_id == payment.order.supplier_company_id
        if role != "admin" and not is_supplier_finance:
            return Response(
                {"detail": "Оспорить поступление может только финансист поставщика или администратор. / 仅卖方财务或管理员可标记未到账争议。"},
                status=status.HTTP_403_FORBIDDEN,
            )
        payment.status = "disputed"
        payment.version += 1
        payment.save()
        return Response(PaymentSerializer(payment, context={"request": request}).data)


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
